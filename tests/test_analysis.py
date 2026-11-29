from __future__ import annotations

import cv2
import numpy as np
import pytest

from lenslab.analysis.color import analyze_color
from lenslab.analysis.exposure import analyze_exposure, luminance
from lenslab.analysis.lens_diagnostics import fringing_mask, vignetting
from lenslab.analysis.noise import analyze_noise
from lenslab.analysis.pipeline import analysis_key, analyze_array, analyze_file, diagnostic_overlay
from lenslab.analysis.quality import assess_quality
from lenslab.analysis.sharpness import analyze_sharpness
from lenslab.analysis.similarity import aligned_pair, composite, ssim


@pytest.mark.parametrize("level,shadow,highlight", [(0, 100, 0), (255, 0, 100), (128, 0, 0)])
def test_clipping_on_constant_images(level, shadow, highlight):
    result = analyze_exposure(np.full((64, 80, 3), level, np.uint8))
    assert result["shadow_pct"] == shadow
    assert result["highlight_pct"] == highlight
    assert result["mean"] == pytest.approx(level, abs=0.0001)
    assert result["histogram"]["luminance"][level] == 5120
    assert sum(result["histogram"]["rgb"]) == 15360


def test_gradient_percentiles_and_thresholds():
    gray = np.tile(np.arange(256, dtype=np.uint8), (128, 1))
    rgb = np.repeat(gray[..., None], 3, axis=2)
    result = analyze_exposure(rgb, shadow=10, highlight=245)
    assert result["median"] == pytest.approx(127.5)
    assert result["shadow_pct"] == pytest.approx(11 / 256 * 100)
    assert result["highlight_pct"] == pytest.approx(11 / 256 * 100)
    assert result["tonal_spread"] > 240
    assert result["percentiles"]["p01"] < result["percentiles"]["p99"]
    assert result["contrast"] > 0.28
    assert result["near_black_pct"] > 0


def test_channel_clipping_is_separate_from_luminance():
    rgb = np.zeros((40, 40, 3), dtype=np.uint8)
    rgb[..., 0] = 255
    result = analyze_exposure(rgb)
    assert result["channel_clipping"]["red"]["highlight_pct"] == 100
    assert result["any_channel_highlight_pct"] == 100
    assert result["highlight_pct"] == 0


@pytest.mark.parametrize("shadow,highlight", [(253, 2), (-1, 255), (0, 256), (100, 100)])
def test_invalid_thresholds(shadow, highlight):
    with pytest.raises(ValueError):
        analyze_exposure(np.zeros((10, 10, 3), np.uint8), shadow, highlight)


def test_blur_reduces_laplacian_and_tenengrad(checkerboard):
    measurements = [analyze_sharpness(cv2.GaussianBlur(checkerboard, (0, 0), sigma)) for sigma in (0.5, 1.5, 3, 5)]
    for key in ("laplacian", "tenengrad"):
        assert all(a[key] > b[key] for a, b in zip(measurements, measurements[1:]))
    result = measurements[0]
    assert len(result["regions"]) == 6
    assert len(result["corners"]) == 4
    assert 0 <= result["uniformity"] <= 1
    assert result["high_frequency_fraction"] > 0


def test_regional_sharpness_finds_sharp_half(checkerboard):
    mixed = checkerboard.copy()
    mixed[:, 128:] = cv2.GaussianBlur(mixed[:, 128:], (0, 0), 4)
    regions = np.array(analyze_sharpness(mixed, 4)["regions"])
    assert regions[:, :2].mean() > regions[:, 2:].mean() * 5


def test_noise_estimates_increase_with_synthetic_noise(rng):
    results = []
    for sigma in (0, 2, 5, 9):
        rgb = np.clip(128 + rng.normal(0, sigma, (256, 256, 3)), 0, 255).astype(np.uint8)
        result = analyze_noise(rgb)
        assert result["confidence"] > 0.5
        results.append(result["luminance_sigma"])
    assert all(a < b for a, b in zip(results, results[1:]))


def test_noise_rejects_texture_and_clipping(checkerboard):
    result = analyze_noise(checkerboard)
    assert result["luminance_sigma"] is None
    assert result["snr_db"] is None
    assert analyze_noise(np.zeros((64, 64, 3), np.uint8))["confidence"] == 0
    assert analyze_noise(np.zeros((4, 4, 3), np.uint8))["luminance_sigma"] is None


def test_noise_confidence_can_withhold_estimate(rng):
    rgb = np.clip(128 + rng.normal(0, 4, (64, 64, 3)), 0, 255).astype(np.uint8)
    result = analyze_noise(rgb, minimum_confidence=0.99)
    assert result["luminance_sigma"] is None
    assert result["patch_count"] > 0


def test_dominant_palette_and_color_balance():
    rgb = np.zeros((100, 100, 3), np.uint8)
    rgb[:75] = [255, 0, 0]
    rgb[75:] = [0, 0, 255]
    result = analyze_color(rgb)
    assert result["palette"][0]["hex"] == "#FF0000"
    assert result["palette"][0]["fraction"] == pytest.approx(0.75)
    assert sum(c["fraction"] for c in result["palette"]) == pytest.approx(1)
    assert result["channel_means"] == pytest.approx([191.25, 0, 63.75])
    assert result["warm_fraction"] > result["cool_fraction"]
    assert result["highly_saturated_pct"] == 100
    assert result["colorfulness"] > 50


@pytest.mark.parametrize("size", [3, 6, 12])
def test_palette_size_limit(rng, size):
    result = analyze_color(rng.integers(0, 256, (80, 80, 3), dtype=np.uint8), size)
    assert 1 <= len(result["palette"]) <= size


def test_invalid_palette():
    with pytest.raises(ValueError):
        analyze_color(np.zeros((10, 10, 3), np.uint8), 2)


def test_quality_deterministic_and_weighted(checkerboard):
    result = analyze_array(checkerboard)
    assert result == analyze_array(checkerboard)
    quality = result["quality"]
    assert 0 <= quality["score"] <= 100
    assert "noise" in quality["unavailable"]
    only_resolution = assess_quality(result["exposure"], result["sharpness"], result["noise"], 6, {"resolution": 1})
    assert only_resolution["score"] == 50
    disabled = assess_quality(result["exposure"], result["sharpness"], result["noise"], 6, {})
    assert disabled["score"] is None


def test_quality_explains_measured_issues(rng):
    rgb = np.full((128, 128, 3), 255, np.uint8)
    result = analyze_array(rgb)
    issues = " ".join(result["quality"]["issues"])
    assert "highlight clipping" in issues
    assert "Low measured edge" in issues
    assert "resolution" in issues
    result = analyze_array(np.zeros_like(rgb))
    assert "shadow clipping" in " ".join(result["quality"]["issues"])
    noisy = np.clip(128 + rng.normal(0, 16, (256, 256, 3)), 0, 255).astype(np.uint8)
    result = analyze_array(noisy)
    assert "Elevated estimated noise" in " ".join(result["quality"]["issues"])


def test_quality_uniformity_warning():
    exposure = {"shadow_pct": 0, "highlight_pct": 0, "tonal_spread": 200}
    sharpness = {"laplacian": 100, "uniformity": 0.1, "center": 200}
    noise = {"luminance_sigma": 0}
    result = assess_quality(exposure, sharpness, noise, 24)
    assert "corner" in result["issues"][0]


@pytest.mark.parametrize("mode", ["Original", "Clipping", "Highlights", "Shadows", "Zebras", "False color", "Focus peaking", "Sharpness map", "Noise map", "Saturation", "Color fringing"])
def test_diagnostic_overlays_preserve_source_and_shape(checkerboard, mode):
    before = checkerboard.copy()
    analysis = analyze_array(checkerboard)
    output = diagnostic_overlay(checkerboard, mode, analysis)
    assert output.shape == checkerboard.shape
    assert output.dtype == np.uint8
    assert np.array_equal(before, checkerboard)


def test_clipping_overlay_pixels():
    rgb = np.array([[[0, 0, 0], [255, 255, 255], [128, 128, 128]]], np.uint8)
    result = diagnostic_overlay(rgb, "Clipping")
    assert result[0].tolist() == [[45, 130, 255], [255, 55, 65], [128, 128, 128]]
    with pytest.raises(ValueError):
        diagnostic_overlay(rgb, "unknown")
    with pytest.raises(ValueError):
        diagnostic_overlay(rgb, "Sharpness map")


def test_analysis_file_and_cache_fingerprint(photo_file):
    key = analysis_key(photo_file, {"max_size": 256})
    assert key != analysis_key(photo_file, {"max_size": 128})
    result = analyze_file(photo_file, {"max_size": 128})
    assert result["analysis_size"] == [128, 128]
    assert "display referred" in result["representation"]
    photo_file.write_bytes(photo_file.read_bytes() + b"padding")
    assert key != analysis_key(photo_file, {"max_size": 256})


@pytest.mark.parametrize("image", [np.zeros((0, 0, 3), np.uint8), np.zeros((8, 8), np.uint8), np.zeros((8, 8, 4), np.uint8), np.zeros((8, 8, 3), float)])
def test_analysis_invalid_input(image):
    with pytest.raises(ValueError):
        analyze_array(image)


def test_ssim_and_composites(checkerboard):
    same = checkerboard.copy()
    blurred = cv2.GaussianBlur(checkerboard, (0, 0), 3)
    assert ssim(checkerboard, same) == pytest.approx(1)
    assert ssim(checkerboard, blurred) < 0.95
    assert not composite(checkerboard, same, "Difference").any()
    assert np.array_equal(composite(checkerboard, blurred, "Overlay", 0), checkerboard)
    assert np.array_equal(composite(checkerboard, blurred, "Overlay", 1), blurred)
    split = composite(checkerboard, blurred, "Split", 0.5)
    assert np.array_equal(split[:, :128], checkerboard[:, :128])
    assert np.array_equal(split[:, 128:], blurred[:, 128:])
    with pytest.raises(ValueError):
        composite(checkerboard, same, "invalid")
    with pytest.raises(ValueError):
        aligned_pair(checkerboard, checkerboard[:100])


def test_vignetting_detects_synthetic_radial_falloff():
    yy, xx = np.mgrid[-1:1:256j, -1:1:256j]
    gray = np.clip(200 * (1 - 0.35 * (xx * xx + yy * yy)), 0, 255).astype(np.uint8)
    result = vignetting(np.repeat(gray[..., None], 3, axis=2))
    assert result["falloff_code_pct"] > 40
    assert result["radial_profile"][0] > result["radial_profile"][-1]
    assert vignetting(np.full((80, 80, 3), 128, np.uint8))["falloff_code_pct"] == pytest.approx(0, abs=0.01)


def test_fringing_candidates_around_colored_edge():
    rgb = np.zeros((80, 80, 3), np.uint8)
    rgb[:, 40:] = [255, 40, 255]
    assert fringing_mask(rgb).any()


@pytest.mark.parametrize("shape", [(1, 1, 3), (2, 12, 3), (12, 2, 3)])
def test_tiny_and_narrow_images_remain_analyzable(shape):
    result = analyze_array(np.full(shape, 100, np.uint8))
    assert result["exposure"]["mean"] == pytest.approx(100)
    assert result["sharpness"]["laplacian"] == 0

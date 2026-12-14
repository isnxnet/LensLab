from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from scipy.special import ndtr

from lenslab.analysis.optics import slanted_edge, field_map, calibrate
from lenslab.analysis.sensor import bayer, characterize, read_plane
from lenslab.services.imaging import correct


def edge(sigma=1.5, slope=.091, offsets=(0, 0, 0)):
    y, x = np.indices((180, 200))
    d = (x - 90 - slope*y)/np.hypot(1, slope)
    return np.stack([.1 + .7*ndtr((d-delta)/sigma) for delta in offsets], axis=2).astype("f")


@pytest.mark.parametrize("sigma", [.6, 1., 1.5, 2.5])
@pytest.mark.parametrize("transpose", [True, False])
def test_gaussian_reference(sigma, transpose):
    a = edge(sigma)
    a = (1-a.transpose(1, 0, 2)) if transpose else a
    result = slanted_edge(a, 4, 3000)
    m = result["metrics"]
    analytic = np.sqrt(np.log(2)/2)/(np.pi*sigma)
    assert m["MTF50 (cy/px)"] == pytest.approx(analytic, rel=.035)
    assert m["MTF50 (lp/mm)"] == pytest.approx(analytic*250, rel=.035)
    assert m["MTF50 (LW/PH)"] == pytest.approx(analytic*6000, rel=.035)
    assert result["curves"][0]["points"][-1][0] == .5


def test_nyquist_and_channel_offsets():
    assert slanted_edge(edge(.25))["metrics"]["MTF50 (cy/px)"] is None
    metrics = slanted_edge(edge(offsets=(1.2, 0, -.55)))["metrics"]
    assert metrics["R−G (px)"] == pytest.approx(1.2, abs=.02)
    assert metrics["B−G (px)"] == pytest.approx(-.55, abs=.02)


@pytest.mark.parametrize("invalid", [edge(slope=0), edge()[:30], np.ones((120,120,3),"f")])
def test_reject_bad_edges(invalid):
    with pytest.raises(ValueError):
        slanted_edge(invalid)


def test_field_measurements(checkerboard):
    a = np.full((140, 140, 3), .6, "f")
    for i in [0,120]:
        for j in [0,120]:
            a[i:i+20, j:j+20] *= .5
    result = field_map(a, True)
    assert result["metrics"]["Mean corner loss (EV)"] == pytest.approx(1)
    assert result["grid"][3,3] == 0
    with pytest.raises(ValueError):
        field_map(a*2, True)
    with pytest.raises(ValueError):
        field_map(a*0)
    check = checkerboard.astype("f")/255
    check[:40, :40] = cv2.GaussianBlur(check[:40,:40], (17,17), 5)
    assert field_map(check)["grid"][0,0] < 40


def board_views():
    # Cast rays through a known distorted pinhole onto a tilted plane of unit squares.
    size = (640, 480)
    K = np.array([[590., 0, 320], [0, 590, 240], [0, 0, 1]])
    dist = np.array([-.18, .04, .001, -.002, 0.])
    y, x = np.indices(size[::-1], dtype="f")
    pts = cv2.undistortPoints(np.stack([x,y], axis=2).reshape(-1,1,2), K, dist)
    rays = np.column_stack((pts[:,0], np.ones(len(pts))))
    for i in range(9):
        r = cv2.Rodrigues(np.array([.32*np.sin(i), .36*np.cos(i), (i-4)*.055]))[0]
        t = np.array([.8*np.cos(i*3), .9*np.sin(i*2), 14.8+i%3])-r@np.array([5,3.5,0])
        xy = (rays*((t@r[:,2])/(rays@r[:,2]))[:,None]-t)@r
        u,v = xy[:,:2].T
        mask = (u>=0)&(u<10)&(v>=0)&(v<7)
        gray = np.where(mask, (np.floor(u)+np.floor(v))%2, .7).reshape(size[::-1])
        gray = cv2.GaussianBlur(gray.astype("f"), (5,5), .8)
        yield np.repeat(gray[...,None], 3, axis=2)


def test_distorted_board_recovery():
    result = calibrate(board_views(), 9, 6)
    assert result["metrics"]["Reprojection RMS (px)"] < .5
    assert result["metrics"]["k1"] == pytest.approx(-.18, abs=.04)
    p = result["calibration"]
    assert p["matrix"][0,0] == pytest.approx(590, rel=.04)
    rgb = next(board_views())
    assert np.mean(abs(correct(rgb, p)-rgb)) > .01
    with pytest.raises(ValueError):
        correct(rgb[::2], p)
    with pytest.raises(ValueError):
        calibrate([rgb]*5, 9, 6)
    with pytest.raises(ValueError):
        calibrate([rgb], 9, 6)
    with pytest.raises(ValueError):
        calibrate([rgb*0], 9, 6)


def test_visible_bayer_offsets_and_signed_subtraction():
    raw = SimpleNamespace(raw_image_visible=np.arange(64, dtype=np.uint16).reshape(8,8),
        raw_pattern=np.array([[0,1],[3,2]]), raw_colors_visible=np.array([[2,3],[1,0]]),
        black_level_per_channel=[40,41,42,43], camera_white_level_per_channel=[1020]*4, color_desc=b"RGBG")
    for name, expected in zip(("B","G1","G2","R"), (-42,-42,-33,-31)):
        a, spec = bayer(raw, name)
        assert a.shape == (4,4) and a[0,0] == expected
        assert spec["white"] == 1020
    raw.raw_pattern = np.zeros((6,6))
    with pytest.raises(ValueError):
        bayer(raw, "G1")


def make_stack(folder):
    rng = np.random.default_rng(5200)
    pattern = rng.normal(1, .02, (128,160))
    frames = []
    for t in (1,2,4,8,16):
        for role in ("dark", "flat"):
            for i in range(5):
                # 0.5 DN/e-, 3 DN read floor, 2 DN/s dark slope, 2% response SD.
                a = 512+2*t+rng.normal(0,3,pattern.shape)
                if role == "flat":
                    a += .5*rng.poisson(300*t*pattern)
                a[7,11] += 100
                path = folder/f"{role}-{t}-{i}.png"
                cv2.imwrite(str(path), np.rint(a).astype(np.uint16))
                frames.append(dict(path=str(path), role=role, seconds=t))
    return frames


def test_known_sensor_stack(tmp_path, context):
    frames = make_stack(tmp_path)
    data = characterize(frames, "Mono", 512, 4095, context)
    m = data["metrics"]
    assert m["Gain (DN/e⁻)"] == pytest.approx(.5, rel=.03)
    assert m["Read estimate (DN)"] == pytest.approx(3, abs=.06)
    assert m["Read estimate (e⁻)"] == pytest.approx(6, rel=.04)
    assert m["Headroom (stops)"] == pytest.approx(np.log2(3581/3), abs=.04)
    assert m["Dark current (e⁻/s)"] == pytest.approx(4, rel=.04)
    assert data["rows"][-1]["PRNU_pct"] == pytest.approx(2, abs=.05)
    assert data["rows"][-1]["SNR"] == pytest.approx(2400/np.sqrt(1209), rel=.025)
    assert [11,7] in data["curves"][-1]["points"]
    partial = characterize(frames[:5]+frames[15:20], "Mono", 512, 4095)
    assert partial["rows"][-1]["PRNU_pct"] is None
    assert len(partial["warnings"]) == 2
    assert characterize(frames[:5],"Mono",512,4095)["metrics"]["Hot candidates"] >= 1
    clipped = characterize(frames, "Mono", 512, 1000)
    assert clipped["warnings"] and not clipped["rows"][-1]["fit"]
    for invalid in [frames[:1], frames[:2]*2, frames[5:10], [dict(frames[0], seconds=0)]]:
        with pytest.raises(ValueError):
            characterize(invalid, "Mono", 512, 4095)


def test_reject_rendered_sensor_data(photo_file):
    for channel in ("Mono", "B"):
        with pytest.raises(ValueError):
            read_plane(photo_file, channel, 0, 4095)

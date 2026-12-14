# Optical and sensor measurements

Use this guide with LensLab 0.2. Measurements describe the supplied data and setup.
These procedures are inspired by laboratory methods. They do not establish ISO 12233
or EMVA 1288 compliance, traceability, absolute optical resolution or sensor accuracy.

## Before a run

1. Fix the camera, lens, framing, target and lighting. Shield against stray light.
   Record camera and lens identifiers, focus distance, aperture, focal length, gain,
   mode, target, temperature, stabilization, firmware, illumination and processing.
   Leave the equipment powered until stable. Check for flicker or rolling bands.
2. Disable lens corrections, digital zoom, dynamic lighting, automatic exposure,
   sharpening, compression, noise reduction and automatic dark subtraction wherever
   the camera permits. Use consistent focus and white balance. Keep original files.
3. Open a lab workspace. Use the current library selection or **Browse**. Sensor
   takes explicit **Darks** and **Flats**. Files may be measured without library
   import. Record the protocol and deviations in the notes.
4. **Run and save new session** stores a snapshot in the open SQLite library. Rerun
   to create another version. Select an older session to restore settings, inputs
   and results. **Save notes to this run** changes only its name and notes. Save
   before switching sessions. The visible results and exports refer to the last
   saved run, even while preparing changes.
5. Export HTML for offline reading, JSON for reuse or long-format CSV for analysis.
   The snapshot includes UTC time, software versions, SHA-256 digests, settings,
   filename order, selected EXIF and numerical results. Paths remain in the local
   library. Review filenames and notes before sharing. For reproduction use the
   same files, versions and settings. A relocated source must be reselected.
   Compare digests and use the recorded normalized region on identical framing.

## Optical Lab

Optical inputs use full oriented source pixels. RAW is demosaiced by LibRaw to
16-bit linear sRGB with camera white balance and automatic brightening disabled.
Color conversion, clipping and demosaicing affect results. PNG/TIFF uses integer
8/16-bit OpenCV decoding without ICC conversion or transparency. Other raster
formats use the normal 8-bit color-managed loader. The default transfer function
is inverse sRGB. Select **Raster input is already linear** only for linear sources.
Relative luminance is 0.2126 R + 0.7152 G + 0.0722 B. The single-region tools use
one frame. **Draw region** applies to the full source, with the preview as a guide.

### Slanted edge and lateral color

Use a clean, flat, achromatic, high-resolution edge near 4:1 contrast. Keep both
plateaus in range. Rotate the target about 5° from vertical or horizontal. Focus
carefully, stabilize and capture repeats. Measure several positions in both axes.
Enclose one straight edge, ideally 100–300 pixels long with at least 15 clear
pixels on either side throughout. Use the image-center and corners for a field
series. Enter pixel pitch in micrometers only for native, uncropped-scale sampling.

The algorithm selects the dominant normal axis, locates smoothed row midpoints,
fits a straight line and bins unsmoothed samples by perpendicular distance at
four samples per pixel. It rejects small, weak, ambiguous, curved, poorly sampled
or out-of-angle edges. The accepted tilt is 2–12°. The line spread function is the
central difference of the edge spread function with a Hamming window. Normalize
the FFT magnitude by DC and divide by sinc(f/2) for the derivative response at
frequency f in cycles per pixel. The first downward 50% and 10% crossings are
linearly interpolated up to 0.5 cycles per pixel. Unreached crossings are unavailable.

- MTF50 in line widths per picture height equals 2 × frequency × full image height.
- Image-plane line pairs/mm equal frequency × 1000 / pixel pitch in µm.
- R−G and B−G are signed differences of median channel midpoint residuals along
  the edge normal, positive towards increasing source x or y. Measure a tangential
  edge for radial lateral shift. This is one projected component. It cannot isolate
  longitudinal color, CFA interactions, channel sharpening or target color errors.

Inspect the ESF for overshoot, aliasing, texture and clipping. Change edge tilt
slightly and repeat. The result includes the entire imaging chain and target blur.
See [Imatest's derivative correction discussion](https://www.imatest.com/2015/04/lsf-correction-factor-for-slanted-edge-mtf-measurements/).

### Field sharpness and shading

For **Sharpness field**, fill the frame with uniformly detailed texture on a flat
plane parallel to the sensor. Lock focus or explicitly label a focus sweep. The
7 × 7 grid reports mean squared 3 × 3 Sobel gradient magnitude as a percentage
of the center. A noisy cell can look sharp. Unequal texture, illumination and
perspective invalidate lens-only comparisons. Check weak cells with slanted edges.

For **Vignetting**, use a diffuse uniform field, defocus surface texture, avoid
clipping, and repeat after rotating the setup to check illumination gradients.
Each cell reports −log₂(mean luminance / center mean). Positive values indicate
falloff. The corner summary uses the four outer cells. Flat-field results include
sensor angular response and possible camera shading correction. Analyze's older
fringing overlay and Tools' display-code falloff have different meanings.

### Checkerboard calibration and correction

Print a flat square checkerboard with a white perimeter. Count interior corners,
columns first. Use a non-square layout such as 9 × 6. Lock lens, zoom and focus.
Capture 10–20 distinct views with varied yaw, pitch, rotation, distance and coverage
out to the corners. Keep the entire board visible. Supply at least five poses with
identical image dimensions. Hold separate frames back for independent checks.

OpenCV detects subpixel corners and fits a pinhole model in pixel units with radial
k1, k2, tangential p1, p2 and k3 fixed at zero. Object coordinates use unit-square
spacing. Inspect per-view RMS residuals in pixels and the saved camera matrix.
The app rejects missing corners, low pose diversity and global RMS above 2 px.
These checks cannot guarantee a valid model. Inspect held-out grid lines before
using **Studio → Lens correction** with the saved session and matching lens,
focus, sensor mode, dimensions and orientation. Blank margins may appear. This
model is unsuitable for strong fisheye distortion.
See [OpenCV camera calibration](https://docs.opencv.org/4.5.3/d7/d21/tutorial_interactive_calibration.html).

## Sensor

Use untouched linear Bayer RAW and select R, G1, G2 or B. Repeat for each plane.
The two greens are indexed in row-major order of the visible 2 × 2 tile. LensLab
subtracts each plane's black level in floating point, retaining negative samples.
No demosaicing, spatial interpolation, white balance, gamma or orientation rotation
is applied. Hot pixel coordinates refer to the zero-based visible mosaic before
rotation. White levels come from channel metadata when available, then global
white. See [rawpy's visible data and channel definitions](https://letmaik.github.io/rawpy/api/rawpy.RawPy.html).

Use **Mono** for already unpacked, single-plane, unsigned 16-bit PNG or TIFF in
digital numbers (DN). Set the actual black and saturation codes. Use uniform
orientation and no transfer curve. Never substitute display images, nonlinear RAW,
sRAW, lossy quantization, X-Trans or cooked DNG. The camera may silently apply
offsets or filtering even in RAW. Verify linearity and inspect clipping fractions.

### Acquisition

1. Keep gain, readout mode and temperature fixed. Avoid gain switching and
   automatic hot pixel suppression. Capture the shortest practical opaque dark
   series with the lens capped and viewfinder sealed. Use 16–64 independent frames
   where practical. Use the same count at several longer times spanning the dark
   signal range. Record actual sensor temperature when available.
2. With a stable uniform source, capture at least eight shutter levels across
   roughly 2–65% of usable code range. Include a mid-level near 50% for PRNU.
   Take matching capped darks at every time. Use a uniform integrating setup
   and verify with repeated source orientations. Keep away from saturation.
3. Load files by role. Check EXIF shutter time or double-click the seconds column
   to override each value. **Set time** assigns seconds to several selected rows.
   Times are grouped exactly. At least two independent
   captures are required per role/time. Duplicate files, known mixed ISO or camera,
   and inconsistent channel layouts or black/white levels are rejected. A dark-only
   run is valid. Flat analyses need a dark reference. Missing time matches use the
   shortest dark for signal and suppress PRNU. Inspect warnings before using results.

### Interpretation

- Each stack computes per-pixel means and unbiased temporal variance with streaming
  updates. The square root of spatially averaged temporal variance is temporal
  noise in DN. Common-mode lamp fluctuations remain included. Shortest-dark RMS is
  a read-noise estimate including quantization and dark shot noise.
- Signal is flat mean minus dark mean. Temporal SNR divides signal by temporal RMS.
  The photon transfer curve plots temporal variance against signal. Fit an unweighted
  straight line to unclipped positive-variance levels between 1% and 70% of the
  black-to-white span. Require three levels spanning over 5% of headroom. Gain
  K in DN/e⁻ is reported only for positive slope and R² ≥ 0.90. The slope SE is
  ordinary least-squares residual uncertainty. Heteroscedasticity, correlated
  pixels, lamp drift or nonlinear response can bias this fit. Inspect residuals.
- Convert read RMS to electrons by dividing by K. Headroom is white minus black
  minus shortest dark mean. Estimated dynamic range is log₂(headroom/read RMS)
  stops or 20 log₁₀ of the ratio in dB. This uses a metadata ceiling and a noise
  floor. It is not measured full well or the EMVA absolute sensitivity threshold.
- Regress dark means on seconds for DN/s. With positive gain and nonnegative
  slope, divide by K for e⁻/s. Two times only determine a secant. Thermal drift,
  black clamping, exposure-dependent offsets and light leaks can dominate it.
- PRNU uses the sample spatial variance of the flat-minus-matched-dark mean image.
  Subtract each stack's temporal variance divided by its frame count. Take the
  square root and divide by signal, expressed as percent. Negative residuals and
  clipped flats give no estimate. No shading fit is removed. Nonuniform lighting,
  dust, vignetting and defects contribute to this apparent PRNU.
- A hot candidate exceeds the longest dark mean image's spatial median by six
  times the largest of scaled MAD (1.4826 × MAD), temporal standard error and
  0.5 DN. Confirm candidates in another stack. The map and exported coordinates
  are diagnostic only. No source pixels are replaced.

The [EMVA 1288 Release 4 Linear standard](https://www.emva.org/wp-content/uploads/EMVA1288Linear_4.0Release.pdf)
provides the methodological background. LensLab does not measure incident photon
flux, quantum efficiency or absolute sensitivity and does not certify cameras.

## Experiments

Select a consistent series. Group by aperture, ISO, shutter duration, focal length
or compensation. Use **Manual** and double-click each X value for other conditions.
Enter the units in notes. Choose a dependent variable and the same region for all
frames. Relative luminance and spatial SD describe the selected region. Gradient
energy is the unnormalized mean squared Sobel magnitude. MTF and shading use the
methods above. Missing metadata and invalid responses stop the run.

Randomize level order when possible. Collect at least four independent replicates
at each level and repeat entire sweeps to investigate drift. Inspect the scatter
before fitting. Bars are sample SD divided by √n, undefined for singletons. These
describe repeatability only. They exclude calibration, illumination, temperature
and other systematic uncertainty. For groups of four or more, flag deviations over
3.5 × 1.4826 × MAD from the median with a 10⁻¹² minimum tolerance. All values remain
in the mean. Check flagged frames manually. Linear and quadratic least squares
give each distinct level equal weight. Coefficients are in ascending powers of X.
An interpolating fit has no residual degrees of freedom. Avoid extrapolation.

## Studio

Develop, register, stack and correct originals using the optical loader above.
Float32 intermediates feed 16-bit sRGB-code TIFF/PNG without metadata, ICC or alpha.
Edit recipes and its 8-bit export remain separate. RGB parade shows preview codes
versus normalized horizontal position. Vectorscope uses BT.709 chroma differences
with logarithmic counts. The preview can obscure clipping or quantization in RAW.

Registration estimates an affine warp from feature matches with a phase-correlation
fallback and ECC refinement. Inspect borders, parallax, subject movement and
repeating textures. Compare's automatic SSIM uses a central rectangle fully covered
after alignment. Studio Register writes the second image on the first grid.
Focus stacking weights local squared Laplacian energy after smoothing. Avoid motion,
focus breathing and specular changes. Halos can remain around depth boundaries.

Bracket a static scene by shutter time alone at fixed ISO and aperture. HDR combines
relative linear pixels divided by seconds, weighting mid-range peak channel values
and excluding peaks ≥0.99. Uncovered or fully clipped pixels fall back to the first
frame. Set shutter seconds manually in source order if EXIF is incomplete. Radiance
HDR writes relative scene values in RGBE. TIFF/PNG normalizes median luminance to
0.18, applies EV, then compresses each channel with x/(1+x). No response-curve
recovery or motion deghosting is performed.

**Capture via gPhoto2** needs an installed [gPhoto2 CLI](https://manpages.debian.org/unstable/gphoto2/gphoto2.1.en.html)
and compatible driver and camera. Select a destination to trigger one capture.
The command requests retention on the camera and saves to a unique folder with a
120-second timeout. Verify the camera's own storage behavior beforehand. The CLI
is optional and unbundled. Alternatively, point **Watch folder** at a manufacturer
utility's download folder. Monitoring lasts for the current library session and
waits for matching size and timestamp across two scans, 3.5 seconds apart.

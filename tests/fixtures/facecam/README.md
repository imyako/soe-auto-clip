# Offline facecam regression asset

**Photo credit: NASA.** This is a cropped, grayscale portion of the NASA Great Images portrait [Commander Eileen M. Collins](https://www.flickr.com/photos/nasacommons/16504233985/). The [scikit-image astronaut documentation](https://scikit-image.org/docs/0.25.x/api/skimage.data.html#skimage.data.astronaut) identifies this NASA image as public domain. Follow [NASA's media use guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/). This head-only crop contains no NASA insignia and is used only for non-promotional software testing; it does not imply NASA's or Eileen Collins's endorsement. There is no footage or audio of her in the fixture. The background, test audio, and caption/verdict inputs are synthetic.

The exact intermediate source is [scikit-image v0.25.2's 512×512 PNG](https://raw.githubusercontent.com/scikit-image/scikit-image/v0.25.2/skimage/data/astronaut.png), SHA-256 `88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5`. The vendored asset is an 80×80, 2,219-byte grayscale JPEG, encoded as plain-text base64 so it can be reviewed and applied as a normal text patch. Its decoded JPEG SHA-256 is `1b6558f3dcd6542e1667c0ec26ea9238f01cc5a1c27835b8ac9014666eb1a43d`.

To recreate offline from the pinned PNG already on disk with OpenCV 4.14.0:

```python
from pathlib import Path
import base64
import cv2

source = cv2.imread("astronaut.png")
gray = cv2.cvtColor(source[35:195, 145:305], cv2.COLOR_BGR2GRAY)
small = cv2.resize(gray, (80, 80), interpolation=cv2.INTER_AREA)
ok, jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 82])
assert ok
Path("nasa-collins-face.jpg.b64").write_bytes(base64.encodebytes(bytes(jpeg)))
```

These coordinates use zero-based x=145, y=35, width=160, height=160, then grayscale conversion, area downsampling, and JPEG quality 82. Re-encoding with a different JPEG library can change the byte hash; the test checks the immutable stored JPEG. At test time the test creates two six-second videos in a temporary directory, placing the **same** portrait either in a corner or at center. It scripts transcript and vision verdicts and checks the independent OpenCV facecam gate, real FFmpeg export, captions, audio, and full decode QA. It never downloads anything or starts Twitch, Whisper, Ollama, or publishing.

Run just this regression with `PYTHONPATH=src python -m unittest discover -s tests -p test_facecam_media_fixture.py -v`. It is also discovered by the standard CI suite. Tests require working OpenCV Haar support, FFmpeg, and FFprobe.

# JOS wordmark path source

The homepage wordmark is frozen to **Noto Sans Bold** vector outlines. The site's `system-ui` bold face resolves to Noto Sans Bold on ASQAB; generating the wordmark as paths makes the logo and the travelling J/O/S endpoints identical across visitor platforms instead of allowing each OS to substitute a different system font. The rest of the site typography remains unchanged.

`assets/wordmark-morph-data.js` is generated from the original J/O/S mask SVGs and `tools/fonts/NotoSans-Bold.ttf`. J, O and S each use compatible closed contours with 128 cubic Bézier segments per contour. The browser interpolates every path coordinate and Bézier control point while moving/resizing each glyph into its final wordmark position. The final static wordmark uses the same target paths as the animation endpoint.

The font is used only as a build-time outline source; the website does not download or serve the font file. Its SIL Open Font License notice is retained in `tools/fonts/COPYRIGHT-OFL.txt`.

Regenerate the data after changing the source logo masks or typeface:

```sh
python3 -m pip install -r tools/wordmark/requirements.txt
python3 tools/wordmark/generate.py
```

Run the static regressions with `python3 -m unittest discover -s tests -p 'test_*.py'`. Run the real-browser acceptance test with `python3 -m pip install -r tests/requirements.txt` followed by `python3 tests/browser_smoke.py` (Chromium/Chrome is required).

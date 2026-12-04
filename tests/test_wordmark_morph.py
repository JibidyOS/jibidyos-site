import json
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_morph_data():
    source = (ROOT / 'assets/wordmark-morph-data.js').read_text(encoding='utf-8')
    prefix = 'window.JOS_WORDMARK_DATA = '
    start = source.find(prefix)
    if start < 0:
        raise AssertionError('Morph data must expose window.JOS_WORDMARK_DATA')
    return json.loads(source[start + len(prefix):].strip().removesuffix(';'))


class WordmarkMorphDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_morph_data()

    def test_wordmark_is_generated_from_the_site_display_face(self):
        self.assertEqual(self.data['font'], 'Noto Sans Bold')
        self.assertEqual(self.data['wordmark']['text'], 'JibidyOS')
        self.assertEqual([item['char'] for item in self.data['wordmark']['glyphs']], list('JibidyOS'))
        self.assertIn('resolved system-ui bold on ASQAB', self.data['fontSource'])

    def test_logo_and_font_contours_have_compatible_bezier_topology(self):
        for key in 'JOS':
            with self.subTest(glyph=key):
                glyph = self.data['glyphs'][key]
                self.assertGreater(glyph['sourceBox']['width'], 0)
                self.assertGreater(glyph['sourceBox']['height'], 0)
                self.assertEqual(len(glyph['source']), len(glyph['target']))
                self.assertEqual(glyph['contours'], glyph['sourceContourCounts'])
                self.assertEqual(len(glyph['contours']), 2 if key == 'O' else 1)
                self.assertTrue(all(count == self.data['segmentsPerContour'] for count in glyph['contours']))
                self.assertNotEqual(glyph['source'], glyph['target'])
                expected_numbers = sum(2 + count * 6 for count in glyph['contours'])
                self.assertEqual(len(glyph['source']), expected_numbers)
                self.assertTrue(all(math.isfinite(value) for value in glyph['source'] + glyph['target']))

    def test_central_logo_has_no_stray_ring_fragments_and_clockwise_orientation(self):
        ring = (ROOT / 'assets/jos-o-ring-mask.svg').read_text()
        outline = (ROOT / 'assets/jos-s-glyph-mask.svg').read_text()
        self.assertEqual(len(re.findall(r'M\s*[-0-9]', ring)), 2)
        self.assertEqual(len(re.findall(r'M\s*[-0-9]', outline)), 1)
        d = re.search(r'd="([^"]+)"', outline).group(1)
        coords = [(float(x),float(y)) for x,y in re.findall(r'([-0-9.]+) ([-0-9.]+)',d)]
        top, bottom = coords[0], coords[12]
        self.assertGreater(top[0] - bottom[0], 90)
        self.assertAlmostEqual(top[0]+bottom[0], 460, places=3)
        self.assertAlmostEqual(top[1]+bottom[1], 460, places=3)

    def test_s_tips_touch_ring_at_rest(self):
        ring = (ROOT / 'assets/jos-o-ring-mask.svg').read_text()
        outline = (ROOT / 'assets/jos-s-glyph-mask.svg').read_text()
        css = (ROOT / 'assets/home-transition.css').read_text()
        script = (ROOT / 'assets/home-transition.js').read_text()
        scale=float(re.search(r'\.dial-s-mask\{width:([\d.]+)%',css).group(1))/100
        self.assertAlmostEqual(scale,float(re.search(r'const sScale = ([\d.]+)',script).group(1)))
        d=re.search(r'd="([^"]+)"',ring).group(1).split('M')
        polys=[[(float(x),float(y)) for x,y in re.findall(r'([\d.]+),([\d.]+)',c)] for c in d[1:]]
        pts=[(float(x),float(y)) for x,y in re.findall(r'([-0-9.]+) ([-0-9.]+)',re.search(r'd="([^"]+)"',outline).group(1))]
        for x,y in (pts[0],pts[12]):
            dx,dy=x-230,y-230
            length=math.hypot(dx,dy)
            ux,uy=dx/length,dy/length
            def radius(poly):
                hits=[]
                for a,b in zip(poly,poly[1:]+poly[:1]):
                    ax,ay=a[0]-280,a[1]-280
                    bx,by=b[0]-a[0],b[1]-a[1]
                    det=ux*by-uy*bx
                    if abs(det)<1e-9: continue
                    t=(ax*by-ay*bx)/det
                    v=(ax*uy-ay*ux)/det
                    if t>0 and 0<=v<=1: hits.append(t)
                return min(hits)
            tip=length*560/460*scale
            self.assertGreater(tip,radius(polys[1]))
            self.assertLess(tip,radius(polys[0]))

    def test_outer_j_has_smooth_curves_and_straight_caps(self):
        svg = (ROOT / 'assets/jos-outer-j-mask.svg').read_text()
        d = re.search(r'd="([^"]+)"', svg).group(1)
        self.assertEqual(d.count('M'), 1)
        self.assertEqual(d.count('L'), 3)
        self.assertEqual(d.count('C'), 8)
        self.assertTrue(d.endswith('Z'))

    def test_wordmark_letters_are_positioned_from_font_metrics(self):
        wordmark = self.data['wordmark']
        self.assertGreater(wordmark['width'], 3000)
        self.assertEqual(wordmark['height'], 1000)
        self.assertEqual(wordmark['unitsPerEm'], 1000)
        self.assertEqual(len(wordmark['glyphs']), 8)
        self.assertTrue(all(item['width'] > 0 and item['height'] > 0 for item in wordmark['glyphs']))
        self.assertTrue(all(item['x'] >= 0 and item['y'] >= 0 for item in wordmark['glyphs']))

    def test_transition_uses_path_interpolation_not_a_fade_swap(self):
        script = (ROOT / 'assets/home-transition.js').read_text(encoding='utf-8')
        self.assertIn('const animateMorph =', script)
        self.assertIn("layer.path.setAttribute('d', pathFromNumbers(values, glyph.contours))", script)
        self.assertIn("layer.path.setAttribute('d', pathFromNumbers(glyph.target, glyph.contours))", script)
        self.assertIn('wordmark-letter-motion', script)

    def test_dial_button_geometry_is_locked_for_all_interaction_states(self):
        css = (ROOT / 'assets/home-transition.css').read_text(encoding='utf-8')
        base = re.search(r'\.dial-core\{([^}]*)\}', css).group(1)
        self.assertIn('transform:translate(-50%,-50%)', base)
        self.assertIn('transition:filter', base)
        self.assertNotIn('transition:transform', base)
        dial_rules = re.findall(r'[^{}]*\.dial-core[^{}]*\{([^}]*)\}', css)
        self.assertTrue(dial_rules)
        self.assertTrue(all('scale(' not in rule for rule in dial_rules))
        self.assertIn('.dial-core:hover,.dial-core:active,.dial-core:focus,.dial-core:focus-visible{transform:translate(-50%,-50%)}', css)
        self.assertIn('@media(max-width:640px)', css)
        script = (ROOT / 'assets/home-transition.js').read_text(encoding='utf-8')
        self.assertIn('scrollbarCompensation', script)
        self.assertIn('previousPaddingRight', script)


if __name__ == '__main__':
    unittest.main()

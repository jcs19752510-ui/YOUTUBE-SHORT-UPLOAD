import os
import tempfile
import unittest

from shorts_maker import render


class RenderTest(unittest.TestCase):
    def test_frame_size_and_fit(self):
        tpl = render.load_template('senior')
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'f.png')
            info = render.make_frame(tpl, ['가나다라마바사', '아자차카타파하'], ['설명 한 줄', '둘째 줄'], out)
            from PIL import Image
            self.assertEqual(Image.open(out).size, (720, 1280))
            self.assertGreater(info['title_size'], 30)

    def test_title_line_count_checked(self):
        tpl = render.load_template('senior')
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                render.make_frame(tpl, ['한 줄뿐'], [], os.path.join(d, 'f.png'))

    def test_too_long_title_rejected(self):
        tpl = render.load_template('senior')
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                render.make_frame(tpl, ['가' * 40, '나'], [], os.path.join(d, 'f.png'))

    def test_bad_segment(self):
        with self.assertRaises(ValueError):
            render.render_short('senior', 'x.mp4', [(5, 3)], ['a', 'b'], [], 'o.mp4')

    def test_cmd_has_concat_and_overlay(self):
        tpl = render.load_template('senior')
        cmd = render.build_cmd(tpl, 'f.png', 's.mp4', [(1, 2), (3, 5)], 'o.mp4')
        fc = cmd[cmd.index('-filter_complex') + 1]
        self.assertIn('concat=n=2', fc)
        self.assertIn('overlay=0:368', fc)


    def test_write_meta_roundtrip_and_validation(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, 'a.mp4')
            side = render.write_meta(v, '제목', '설명', ['태그'])
            self.assertEqual(json.load(open(side, encoding='utf-8'))['title'], '제목')
            with self.assertRaises(ValueError):
                render.write_meta(v, '', '설명', [])


if __name__ == '__main__':
    unittest.main()

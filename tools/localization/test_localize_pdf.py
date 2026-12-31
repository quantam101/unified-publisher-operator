import copy, tempfile, unittest, json
from pathlib import Path
import fitz
from localize_pdf import extract, validate, render, format_request

class LocalizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name); self.source=self.root/'source.pdf'
        with fitz.open() as doc:
            p=doc.new_page(width=400,height=300)
            p.insert_text((145,70),'Book 01',fontsize=16)
            p.insert_text((70,130),'Choose a path.',fontsize=14)
            p.draw_rect(fitz.Rect(60,160,340,250),color=(0,0,0),width=3);doc.save(self.source)
        self.manifest=extract(self.source)
        self.edition={"source_sha256":self.manifest["source_sha256"],"locale":"es-419","title":"Libro 01","translations":[
            {"id":self.manifest["segments"][0]["id"],"text":"Libro 01","max_width":250},
            {"id":self.manifest["segments"][1]["id"],"text":"Elige un camino.","max_width":200}]}
        self.regular=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        self.bold=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
    def tearDown(self): self.tmp.cleanup()
    def test_request_stable(self):
        self.assertEqual(extract(self.source),self.manifest)
        q=format_request(self.manifest,'fr-CA','families','Canada')
        self.assertEqual(len(q['segments']),2); self.assertEqual(q['locale'],'fr-CA')
    def test_no_selectable_text_rejected(self):
        scan=self.root/"no-text.pdf"
        with fitz.open() as doc:
            doc.new_page().draw_rect(fitz.Rect(20,20,120,150));doc.save(scan)
        with self.assertRaisesRegex(ValueError,"no selectable text"):
            extract(scan)
    def test_complete(self):self.assertEqual(validate(self.manifest,self.edition),[])
    def test_missing(self):
        e=copy.deepcopy(self.edition);e['translations'].pop();self.assertTrue(validate(self.manifest,e))
    def test_duplicate(self):
        e=copy.deepcopy(self.edition);e['translations'].append(e['translations'][0]);self.assertTrue(validate(self.manifest,e))
    def test_wrong_version(self):
        e=copy.deepcopy(self.edition);e['source_sha256']='0'*64;self.assertTrue(validate(self.manifest,e))
    def test_wrong_number(self):
        e=copy.deepcopy(self.edition);e['translations'][0]['text']='Libro 02';self.assertTrue(validate(self.manifest,e))
    def test_empty_placeholder(self):
        for text in ('','TODO Translate me'):
            e=copy.deepcopy(self.edition);e['translations'][0]['text']=text;self.assertTrue(validate(self.manifest,e))
    def test_unordered(self):
        e=copy.deepcopy(self.edition);e['translations'].reverse();self.assertTrue(validate(self.manifest,e))
    def test_render_real_pdf(self):
        self.assertTrue(self.regular.is_file(),'Install fonts-dejavu-core')
        out=self.root/'translated.pdf';audit=render(self.source,self.edition,out,self.regular,self.bold)
        self.assertEqual(audit['segments_rendered'],2)
        with fitz.open(out) as d:
            self.assertEqual(len(d),1);self.assertIn('Elige un camino.',d[0].get_text())
            self.assertNotIn('Choose a path.',d[0].get_text());self.assertEqual((d[0].rect.width,d[0].rect.height),(400,300))
            self.assertEqual(len(d[0].get_drawings()),1)
        self.assertEqual(audit['release_status'],'EDITORIAL_REVIEW_REQUIRED')
    def test_complex_script_fails_closed(self):
        e=copy.deepcopy(self.edition);e['locale']='ar';e['translations'][1]['text']='اختر طريقًا.'
        with self.assertRaisesRegex(ValueError,'complex script'):
            render(self.source,e,self.root/'bad.pdf',self.regular,self.bold)
    def test_glyph_missing_fails_closed(self):
        e=copy.deepcopy(self.edition);e['translations'][1]['text']='文字'
        with self.assertRaisesRegex(ValueError,'missing glyph'):
            render(self.source,e,self.root/'bad.pdf',self.regular,self.bold)
    def test_overflow_fails_closed(self):
        e=copy.deepcopy(self.edition);e['translations'][1]['text']='Mucho texto '*100
        with self.assertRaisesRegex(ValueError,'layout revision'):
            render(self.source,e,self.root/'bad.pdf',self.regular,self.bold)
if __name__=='__main__':unittest.main()

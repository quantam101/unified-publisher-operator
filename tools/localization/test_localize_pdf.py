import copy, tempfile, unittest, json, subprocess, sys, os
from unittest.mock import patch
from pathlib import Path
import fitz
from localize_pdf import extract, validate, render, format_request, promote_staged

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
    def test_numeric_semantics(self):
        s=copy.deepcopy(self.manifest)
        s['segments'][0]['text']='Weight: -1.5 kg; 12 and 34.'
        for changed in ('Peso: -15 kg; 12 y 34.', 'Peso: 1,5 kg; 12 y 34.', 'Peso: -1,5 kg; 1234.'):
            e=copy.deepcopy(self.edition);e['translations'][0]['text']=changed
            self.assertTrue(validate(s,e),changed)
        e=copy.deepcopy(self.edition);e['translations'][0]['text']='Peso: -1,5 kg; 12 y 34.'
        self.assertEqual(validate(s,e),[])
    def test_preserve_prior_on_recovery_failure(self):
        out=self.root/'translated.pdf';render(self.source,self.edition,out,self.regular,self.bold)
        before=out.read_bytes()
        e=copy.deepcopy(self.edition);e['translations'][1]['text']='leer\\tmás'.replace('\\t','\t')
        with self.assertRaises(ValueError):
            render(self.source,e,out,self.regular,self.bold)
        self.assertEqual(out.read_bytes(),before)
        self.assertEqual(sorted(x.name for x in self.root.iterdir()),['source.pdf','translated.pdf'])
    def test_multiline_collision(self):
        src=self.root/'collision.pdf'
        with fitz.open() as doc:
            p=doc.new_page(width=400,height=300)
            p.insert_text((100,80),'Line one',fontsize=14)
            p.insert_text((100,95.96),'Line two',fontsize=14)
            doc.save(src)
        m=extract(src)
        e={'source_sha256':m['source_sha256'],'locale':'es-419','translations':[
            {'id':m['segments'][0]['id'],'text':'Uno\nDos','max_width':150},
            {'id':m['segments'][1]['id'],'text':'Tres','max_width':150}]}
        with self.assertRaisesRegex(ValueError,'collision'):
            render(src,e,self.root/'overlap.pdf',self.regular,self.bold)
    def test_ambiguous_and_leading_decimal(self):
        s=copy.deepcopy(self.manifest)
        e=copy.deepcopy(self.edition)
        s['segments'][0]['text']='1,234'
        e['translations'][0]['text']='1,234'
        self.assertIn('ambiguous',str(validate(s,e)))
        s['segments'][0]['text']='.5'
        e['translations'][0]['text']='5'
        self.assertTrue(validate(s,e))
        e['translations'][0]['text']='0,5'
        self.assertEqual(validate(s,e),[])
    def test_no_output_on_new_failed_render(self):
        e=copy.deepcopy(self.edition);e['translations'][1]['text']='leer\tmás'
        out=self.root/'bad.pdf'
        with self.assertRaises(ValueError):
            render(self.source,e,out,self.regular,self.bold)
        self.assertFalse(out.exists())
        self.assertEqual([x.name for x in self.root.iterdir()],['source.pdf'])
    def test_natural_todo_not_placeholder(self):
        for locale,text in [('pt-BR','Leia todo o livro.'),('es-419','Lee todo el libro.'),('pt-BR','TODO O LIVRO')]:
            e=copy.deepcopy(self.edition);e['locale']=locale;e['translations'][1]['text']=text
            self.assertEqual(validate(self.manifest,e),[])
        for text in ('TODO','TODO: tradução pendente','TODO Translate me','PLACEHOLDER','TBD'):
            e=copy.deepcopy(self.edition);e['translations'][1]['text']=text
            self.assertIn('placeholder',str(validate(self.manifest,e)))
    def cli(self,*args):
        return subprocess.run([sys.executable,str(Path(__file__).with_name('localize_pdf.py')),*map(str,args)],capture_output=True,text=True)
    def test_cli_alias_protection(self):
        edition=self.root/'edition.json';edition.write_text(json.dumps(self.edition))
        regular=self.root/'regular.ttf';regular.write_bytes(self.regular.read_bytes())
        bold=self.root/'bold.ttf';bold.write_bytes(self.bold.read_bytes())
        out=self.root/'out.pdf';out.write_bytes(b'old PDF')
        audit=self.root/'audit.json';audit.write_bytes(b'old audit')
        alias=self.root/'source-alias.pdf';os.link(self.source,alias)
        sym=self.root/'edition-link';sym.symlink_to(edition)
        paths=[self.source,edition,regular,bold,out,audit,alias,sym]
        before={p:p.read_bytes() for p in paths}
        for bad in [self.source,edition,regular,bold,out,alias,sym]:
            r=self.cli('render',self.source,edition,out,'--regular',regular,'--bold',bold,'--audit',bad)
            self.assertNotEqual(r.returncode,0,str(bad))
            self.assertEqual({p:p.read_bytes() for p in paths},before)
        for bad in [self.source,alias,regular,bold,sym]:
            r=self.cli('render',self.source,edition,bad,'--regular',regular,'--bold',bold,'--audit',audit)
            self.assertNotEqual(r.returncode,0,str(bad))
            self.assertEqual({p:p.read_bytes() for p in paths},before)
        for bad in [self.source,alias]:
            r=self.cli('request',self.source,bad,'--locale','es-419','--audience','families','--region','US')
            self.assertNotEqual(r.returncode,0)
            self.assertEqual({p:p.read_bytes() for p in paths},before)
    def test_audit_stage_failure_preserves_last_good(self):
        edition=self.root/'edition.json';edition.write_text(json.dumps(self.edition))
        out=self.root/'out.pdf';out.write_bytes(b'old PDF')
        audit=self.root/'missing'/'audit.json'
        result=self.cli('render',self.source,edition,out,'--regular',self.regular,'--bold',self.bold,'--audit',audit)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(out.read_bytes(),b'old PDF')
    def test_numeric_symbols(self):
        s=copy.deepcopy(self.manifest);e=copy.deepcopy(self.edition)
        for src,dst in [('－5','5'),('5%','5'),('1/2','1:2'),('½','1:2'),('5‰','5%')]:
            s['segments'][0]['text']=src;e['translations'][0]['text']=dst
            self.assertTrue(validate(s,e),(src,dst))
        for src,dst in [('－5','−5'),('5%','5 %'),('1/2','1⁄2'),('½','1/2')]:
            s['segments'][0]['text']=src;e['translations'][0]['text']=dst
            self.assertEqual(validate(s,e),[],(src,dst))

    def test_promotion_rollback(self):
        output=self.root/'old.pdf';output.write_bytes(b'prior PDF')
        audit=self.root/'audit.json';audit.write_bytes(b'prior audit')
        nextpdf=self.root/'candidate.pdf';nextpdf.write_bytes(b'candidate PDF')
        nextaudit=self.root/'candidate.json';nextaudit.write_bytes(b'candidate audit')
        before=set(self.root.iterdir())
        real_replace=os.replace
        def rejecting_replace(src,dst):
            if Path(dst)==audit:
                raise OSError('simulated second promotion failure')
            return real_replace(src,dst)
        with patch('localize_pdf.os.replace',side_effect=rejecting_replace):
            with self.assertRaisesRegex(OSError,'simulated'):
                promote_staged([self.source],[(nextpdf,output),(nextaudit,audit)])
        self.assertEqual(output.read_bytes(),b'prior PDF')
        self.assertEqual(audit.read_bytes(),b'prior audit')
        self.assertEqual(set(self.root.iterdir()),before-{nextpdf})
    def test_cli_output_hardlink_and_symlink_alias(self):
        edition=self.root/'edition.json';edition.write_text(json.dumps(self.edition))
        output=self.root/'edition.pdf';output.write_bytes(b'prior PDF')
        audit=self.root/'audit.json';os.link(output,audit)
        result=self.cli('render',self.source,edition,output,'--regular',self.regular,'--bold',self.bold,'--audit',audit)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(output.read_bytes(),b'prior PDF')
        self.assertEqual(audit.read_bytes(),b'prior PDF')
        audit.unlink();audit.symlink_to(self.root/'missing')
        result=self.cli('render',self.source,edition,output,'--regular',self.regular,'--bold',self.bold,'--audit',audit)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(output.read_bytes(),b'prior PDF')
        self.assertFalse((self.root/'missing').exists())
    def test_cli_success_audit_matches(self):
        edition=self.root/'edition.json';edition.write_text(json.dumps(self.edition))
        output=self.root/'out.pdf';output.write_bytes(b'prior PDF')
        audit=self.root/'audit.json';audit.write_bytes(b'prior audit')
        result=self.cli('render',self.source,edition,output,'--regular',self.regular,'--bold',self.bold,'--audit',audit)
        self.assertEqual(result.returncode,0,result.stderr)
        import hashlib
        self.assertEqual(json.loads(audit.read_text())['output_sha256'],hashlib.sha256(output.read_bytes()).hexdigest())
        self.assertFalse(any(p.name.startswith('.localize-') for p in self.root.iterdir()))

if __name__=='__main__':unittest.main()

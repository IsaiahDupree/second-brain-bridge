import io, tarfile, tempfile, unittest
from pathlib import Path
from build_obsidian_projection import build, COLLECTIONS
from extract_vault_stage import extract

class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name)
        self.research=self.base/'research';self.research.mkdir()
        self.books=self.base/'books';self.books.mkdir()
        (self.research/'Home.md').write_text('# Home\n[[Existing idea]]\n')
        (self.research/'Existing idea.md').write_text('---\ntags: [test]\n---\n# Existing idea\n')
        for i,folder in enumerate(COLLECTIONS):
            p=self.books/folder;p.mkdir(parents=True)
            extra = '\n### Source note 0 — as "A cited topic"\n' if i == 1 else ''
            (p/f'Note {i}.md').write_text(f'# Source note {i}\n{extra}')
        self.output=self.base/'projection.tar'
    def tearDown(self): self.tmp.cleanup()
    def test_real_archive_preserves_links_and_adds_only_collection_membership(self):
        result=build(self.research,self.books,self.output,'2026-11-27','/Mac Research','/Mac Books')
        self.assertEqual(result['counts']['research_markdown'],2)
        self.assertEqual(result['counts']['book_notes'],4)
        self.assertEqual(result['counts']['matched_book_citations'],1)
        self.assertEqual(result['generated_hubs'],5)
        with tarfile.open(self.output) as tar:
            home=tar.extractfile('Home.md').read().decode()
            frontmatter=tar.extractfile('Existing idea.md').read().decode()
            note=tar.extractfile('Indexed Collections/Trading Knowledge/books/Note 0.md').read().decode()
            hub=tar.extractfile('Second Brain Projection/Trading Book Summaries.md').read().decode()
            strategy=tar.extractfile('Indexed Collections/Trading Knowledge/strategies/Note 1.md').read().decode()
            self.assertGreater(tar.getmember('Home.md').mtime, 1700000000)
        self.assertIn('[[Existing idea]]',home)
        self.assertTrue(frontmatter.startswith('---\ntags: [test]\n---\n'))
        self.assertIn('Dated snapshot',frontmatter)
        self.assertIn('file:///Mac%20Research/Existing%20idea.md',frontmatter)
        self.assertIn('file:///Mac%20Books/Trading%20Knowledge/books/Note%200.md',note)
        self.assertIn('[[Second Brain Projection/Trading Book Summaries|Trading Book Summaries]]',note)
        self.assertIn('[[Indexed Collections/Trading Knowledge/books/Note 0]]',hub)
        self.assertIn('[[Indexed Collections/Trading Knowledge/books/Note 0]]',strategy)
        self.assertIn('do not independently verify',strategy)
        stage=self.base/'extracted'
        report=extract(self.output,stage,result['archive_sha256'])
        self.assertEqual(report['notes'],11)
        self.assertTrue((stage/'Second Brain Projection.md').exists())
    def test_rejects_links_and_preserves_existing_output(self):
        (self.research/'bad.md').symlink_to(self.research/'Home.md')
        with self.assertRaises(ValueError): build(self.research,self.books,self.output,'2026-11-27','/Mac Research','/Mac Books')
        self.assertFalse(self.output.exists())
        self.output.write_text('already here')
        with self.assertRaises(ValueError): build(self.research,self.books,self.output,'2026-11-27','/Mac Research','/Mac Books')
        self.assertEqual(self.output.read_text(),'already here')
    def test_ambiguous_titles_do_not_create_citation_links(self):
        (self.books/'Trading Knowledge/books/duplicate.md').write_text('# Source note 0\n')
        result=build(self.research,self.books,self.output,'2026-11-27','/Mac Research','/Mac Books')
        self.assertEqual(result['counts']['matched_book_citations'],0)

if __name__=='__main__': unittest.main()

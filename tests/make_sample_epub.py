"""Build a small sample EPUB (original text) for testing: python tests/make_sample_epub.py out.epub"""
import subprocess
import sys
import tempfile
from pathlib import Path

from ebooklib import epub

COPYRIGHT = "<h2>Copyright</h2><p>Sample text written for testing epub-audiobook. Free to use.</p>"

CH12 = """
<h2 id="ch1">CHAPTER I. The Lighthouse</h2>
<p>The storm had been building since noon, and by dusk the sea was a grey wall of noise.
Mira climbed the last of the iron stairs, her lantern swinging, and pushed open the door to the lamp room.</p>
<p>“Is anyone up here?” she called.</p>
<p>Nobody answered. The great lens turned slowly, throwing its beam out across the dark water.</p>
<p>“Mira! Come down at once!” shouted Tomas from the foot of the stairs.</p>
<p>“Not yet,” she said. “The lamp is failing. If it goes out, the <i>Albatross</i> will never find the harbour.”</p>
<p>“Then we fix it together,” Tomas replied, and she heard his boots on the stairs.</p>
<p>She smiled despite the cold. He was always there when it mattered.<sup><a href="#n1">1</a></sup></p>
<h2 id="ch2">CHAPTER II. The Signal</h2>
<p>By midnight the wind had dropped to a low moan. Tomas wiped oil from his hands and stared at the old brass mechanism.</p>
<p>“Do you hear that?” Mira whispered.</p>
<p>Far out on the water, a horn sounded, three short blasts and one long.</p>
<p>“That’s them,” Tomas said quietly. “They’re close. Too close to the rocks.”</p>
<p>“Then we light the flare,” she said.</p>
<p>“The flare is wet...”</p>
<p>“Then we dry it!”</p>
<p>They worked in silence, fingers trembling, while the dark pressed against the glass.</p>
"""

CH3 = """
<h2>CHAPTER III</h2>
<p>Morning came gently, washing the island in pale gold light.</p>
<p><em>We did it,</em> Mira thought. <em>We actually did it.</em></p>
<p>The <i>Albatross</i> sat at anchor in the bay, her sails torn but her crew alive. Down on the quay, the sailors were laughing and embracing their families.</p>
<p class="center">* * *</p>
<p>Years later, when the lighthouse was automated and the keepers had gone, Mira would still walk the cliff path at dusk.</p>
<p>“Some nights,” she told her granddaughter, “I still hear that horn.”</p>
<p>The old woman fell silent, and the two of them watched the beam turn, and turn, and turn.</p>
"""


def page(title, body, fname):
    item = epub.EpubHtml(title=title, file_name=fname, lang="en")
    item.content = f"<html><body>{body}</body></html>"
    return item


def make(path: str) -> None:
    book = epub.EpubBook()
    book.set_identifier("epub-audiobook-sample-1")
    book.set_title("The Keeper's Light")
    book.set_language("en")
    book.add_author("Sample Author")
    with tempfile.TemporaryDirectory() as td:
        cover = Path(td) / "cover.jpg"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "color=c=0x1d3557:s=600x800", "-frames:v", "1", str(cover)], check=True)
        book.set_cover("cover.jpg", cover.read_bytes())
    c0 = page("Copyright", COPYRIGHT, "copyright.xhtml")
    c12 = page("Chapters", CH12, "part1.xhtml")
    c3 = page("Chapter 3", CH3, "part2.xhtml")
    notes = page("Notes", '<h2>Notes</h2><p id="n1">1. Tomas had kept the light for thirty years.</p>', "notes.xhtml")
    for c in (c0, c12, c3, notes):
        book.add_item(c)
    book.toc = [epub.Link("copyright.xhtml", "Copyright", "cp"),
                epub.Link("part1.xhtml#ch1", "Chapter I. The Lighthouse", "c1"),
                epub.Link("part1.xhtml#ch2", "Chapter II. The Signal", "c2"),
                epub.Link("part2.xhtml", "Chapter III", "c3"),
                epub.Link("notes.xhtml", "Notes", "n")]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", c0, c12, c3, notes]
    epub.write_epub(path, book)


if __name__ == "__main__":
    make(sys.argv[1] if len(sys.argv) > 1 else "sample.epub")

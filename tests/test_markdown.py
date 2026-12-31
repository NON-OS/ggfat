"""How the page shows what a model writes: formulas as signs, and nothing in them runs as HTML."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "web/js/markdown.js"


@unittest.skipUnless(shutil.which("node"), "needs node")
class Markdown(unittest.TestCase):
    def shown(self, *texts: str) -> list[str]:
        script = ("globalThis.document = { addEventListener() {} };\n" + PAGE.read_text()
                  + f"\nconsole.log(JSON.stringify({json.dumps(texts)}.map(md)));")
        done = subprocess.run(["node", "--input-type=module"], input=script, capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_formulas_are_signs(self):
        alone = '<p><span class="math alone">{}</span></p>'
        self.assertEqual(self.shown(r"$$569 \times 0.35 = 199.15$$", r"\[ \frac{a+b}{2} \approx \sqrt{16} \]", r"so \(x^2 \leq 10^{-3}\).", r"$E = mc^2$",
                                    "$$\\begin{aligned} a &= 1 \\\\ b &= 35\\% \\end{aligned}$$"),
                         [alone.format("569 × 0.35 = 199.15"), alone.format("(a+b)/2 ≈ √16"),
                          '<p>so <span class="math">x<sup>2</sup> ≤ 10<sup>-3</sup></span>.</p>', '<p><span class="math">E = mc<sup>2</sup></span></p>',
                          alone.format("a  = 1<br>b  = 35%")])

    def test_stars_in_code_stay(self):
        self.assertEqual(self.shown("`**kwargs` and `**opts`, **bold**"), ["<p><code>**kwargs</code> and <code>**opts</code>, <b>bold</b></p>"])

    def test_a_line_between_two_parts(self):
        self.assertEqual(self.shown("a\n\n---\n\nb", "* * *", "- one\n- two", "| a |\n|---|\n| b |"),
                         ["<p>a</p><hr><p>b</p>", "<hr>", "<ul><li>one</li><li>two</li></ul>",
                          '<p>| a |</p><p>|---|</p><p>| b |</p>'])

    def test_money_code_and_paths_stay_as_they_are(self):
        self.assertEqual(self.shown("from $5 to $10", "`$$a \\times b$$`", "```sh\necho $$x$$\n```")[:2], ["<p>from $5 to $10</p>", "<p><code>$$a \\times b$$</code></p>"])
        self.assertIn("echo $$x$$", self.shown("```sh\necho $$x$$\n```")[0])

    def test_a_formula_cannot_carry_html(self):
        said = "".join(self.shown(r"$$\text{<img src=x onerror=alert(1)>} \times 1$$", r"\(<script>a=1</script>\)"))
        self.assertNotIn("<img", said)
        self.assertNotIn("<script", said)


if __name__ == "__main__":
    unittest.main()

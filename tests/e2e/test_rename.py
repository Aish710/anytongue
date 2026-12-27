import unittest

from test_browser import BrowserCase, expect, wav


class ChangingNames(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_renaming_the_person_i_call_and_myself(self):
        me, her = self.open("me"), self.open("her")
        expect(her.locator("#rename")).to_be_hidden()
        answers = iter(["<b>Nani</b>", "Sam"])
        me.on("dialog", lambda d: d.accept(next(answers)))
        me.click("#tab-contacts")
        me.locator("#contacts li").first.get_by_text("Rename").click()
        expect(me.locator("#who")).to_have_text("<b>Nani</b>")   # shown as text, never as markup
        expect(me.locator("#invite")).to_contain_text("<b>Nani</b>")
        me.click("#rename")
        expect(her.locator("#who")).to_have_text("Sam", timeout=10000)


if __name__ == "__main__":
    unittest.main()

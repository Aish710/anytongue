from support import CallCase, call


class Names(CallCase):
    def test_each_person_sees_the_other_persons_chosen_name(self):
        self.assertEqual(self.post("me", "/names", json={"me": "Sam", "her": "Nani"}).status_code, 200)
        self.assertEqual(self.get("me", "/info").get_json()["other"], "Nani")
        self.assertEqual(self.get("her", "/info").get_json()["other"], "Sam")
        self.assertEqual(self.get("her", "/ring").get_json()["other"], "Sam")

    def test_the_other_person_cannot_rename_anyone(self):
        self.assertEqual(self.post("her", "/names", json={"me": "X", "her": "Y"}).status_code, 403)
        self.assertEqual(call.NAMES, {"me": "Aishani", "her": "Grandma"})

    def test_blank_long_and_odd_input(self):
        self.post("me", "/names", json={"me": "   ", "her": "N" * 80})
        self.assertEqual(call.NAMES, {"me": "Aishani", "her": "N" * 30})
        self.assertEqual(self.post("me", "/names", json=["x"]).status_code, 200)
        self.assertEqual(self.post("me", "/names", data="nonsense").status_code, 200)

    def test_names_are_remembered_and_a_damaged_file_is_ignored(self):
        self.post("me", "/names", json={"me": "Sam", "her": "ନାନୀ"})
        call.NAMES.update(me="Caller", her="Friend")
        call.load_names()
        self.assertEqual(call.NAMES, {"me": "Sam", "her": "ନାନୀ"})
        with open(call.NAMES_FILE, "w") as f:
            f.write("{broken")
        call.load_names()
        self.assertEqual(call.NAMES["me"], "Sam")

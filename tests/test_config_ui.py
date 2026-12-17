"""Host checks for configuration page structure."""

import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ConfigUITest(unittest.TestCase):
    def test_first_steps_page_is_not_registered(self):
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        page_list = (ROOT / "src/mui/ConfigPageList.c").read_text()
        makefile = (ROOT / "src/Makefile").read_text()

        self.assertNotIn("FirstStepsConfigPageObject", window)
        self.assertNotIn("cp_FirstSteps", window)
        self.assertNotIn("cp_FirstSteps", page_list)
        self.assertNotIn("FirstStepsConfigPage.o", makefile)
        self.assertFalse((ROOT / "src/mui/FirstStepsConfigPage.c").exists())
        self.assertIn("data->visitedPages[cp_TCPIP] = TRUE", window)

    def test_timezone_and_local_codeset_are_on_mixed_page(self):
        mixed = (ROOT / "src/mui/MixedConfigPage.c").read_text()

        self.assertIn('GroupFrameT(tr(MSG_CO_SYSTEMSETTINGS))', mixed)
        self.assertIn("PO_DEFCODESET_LOCAL", mixed)
        self.assertIn("GR_TZONE = TZoneChooserObject", mixed)
        self.assertIn("strlcpy(CE->Location", mixed)
        self.assertIn("strlcpy(CE->DefaultLocalCodeset", mixed)


if __name__ == "__main__":
    unittest.main()

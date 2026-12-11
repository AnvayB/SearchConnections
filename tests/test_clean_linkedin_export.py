"""
Offline tests for clean_linkedin_export.py (raw LinkedIn export -> app CSV).
Run with: make test-clean   (or: python3 tests/test_clean_linkedin_export.py -v)
"""

import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import clean_linkedin_export as cle  # noqa: E402

RAW = (
    "Notes:\n"
    '"When exporting your connection data, you may notice that some of the email addresses are missing."\n'
    "\n"
    "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
    "Suchi,Singh,https://www.linkedin.com/in/suchi,suchi@example.com, Oracle ,Principal  Engineer,27 Nov 2026\n"
    ",,,,,,03 Jul 2026\n"
    'Pradeep,Vashishtha (pradeep@example.com),https://www.linkedin.com/in/pv,,"Fitbit, Inc.",Product @ Fitbit,01 Jan 2020\n'
    "Ana,Lee,https://www.linkedin.com/in/ana,,,,05 May 2019\n"
)


class CleanExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.raw = self.dir / "MandarConnections-112926.csv"
        self.raw.write_text(RAW, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            cle.main([*map(str, args), "--output-dir", str(self.dir)])
        return out.getvalue(), err.getvalue()

    def read_output(self):
        with (self.dir / "mandar-connections_updated.csv").open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            return reader.fieldnames, list(reader)

    def test_owner_comes_from_file_name(self):
        self.assertEqual(cle.owner_from_filename("original_files/MihirConnections-112926.csv"), "mihir")
        # a last name, with or without an underscore, is not part of the owner
        self.assertEqual(cle.owner_from_filename("MihirSambhusConnections-112926.csv"), "mihir")
        self.assertEqual(cle.owner_from_filename("MakrandMhaiskar_Connections-120226.csv"), "makrand")
        self.assertEqual(cle.owner_from_filename("AnilConnections-112626.csv"), "anil")
        with self.assertRaises(ValueError):
            cle.owner_from_filename("connections.csv")

    def test_output_has_app_columns_and_no_email(self):
        self.run_cli(self.raw)
        fields, rows = self.read_output()
        self.assertEqual(fields, cle.COLUMNS)
        self.assertNotIn("Email Address", fields)
        text = (self.dir / "mandar-connections_updated.csv").read_text(encoding="utf-8")
        self.assertNotIn("@example.com", text, "emails are gone, including one typed into a name")
        self.assertIn("Product @ Fitbit", text, "an @ in a job title is kept")

    def test_rows_are_cleaned(self):
        self.run_cli(self.raw)
        _, rows = self.read_output()
        self.assertEqual([r["First Name"] for r in rows], ["Suchi", "Pradeep", "Ana"], "blank row dropped, order kept")
        self.assertEqual(rows[0]["Company"], "Oracle")
        self.assertEqual(rows[0]["Position"], "Principal Engineer")
        self.assertEqual(rows[0]["Connected On"], "27 Nov 2026")
        self.assertEqual(rows[1]["Last Name"], "Vashishtha")
        self.assertEqual(rows[1]["Company"], "Fitbit, Inc.")
        self.assertEqual(rows[2]["Company"], "", "a person with no company is kept")
        for col in ("Still_Employed", "Employment_Changed", "Previous_Company", "Hidden"):
            self.assertEqual({r[col] for r in rows}, {""})

    def test_decorative_symbols_are_removed_from_names(self):
        row = dict.fromkeys(cle.COPIED, "")
        row.update({"First Name": "\u265e Garrett", "Last Name": "Arora  \u2601",
                    "Company": "Acme\u00ae", "URL": "https://x/in/g"})
        out, _ = cle.transform([row])
        self.assertEqual((out[0]["First Name"], out[0]["Last Name"]), ("Garrett", "Arora"))
        self.assertEqual(out[0]["Company"], "Acme\u00ae", "only names are touched")
        # accents, apostrophes, brackets and other scripts are part of a name
        for name in ("D\u2019Amico", "Wen (\u6eab\u514b\u52e4)", "Fran\u00e7ois", "(Rogers) Smith"):
            row["Last Name"] = name
            self.assertEqual(cle.transform([row])[0][0]["Last Name"], name)

    def test_existing_list_is_not_overwritten_without_force(self):
        target = self.dir / "mandar-connections_updated.csv"
        target.write_text("curated\n", encoding="utf-8")
        _, err = self.run_cli(self.raw)
        self.assertIn("already exists", err)
        self.assertEqual(target.read_text(encoding="utf-8"), "curated\n")
        self.run_cli(self.raw, "--force")
        self.assertNotEqual(target.read_text(encoding="utf-8"), "curated\n")


if __name__ == "__main__":
    unittest.main()

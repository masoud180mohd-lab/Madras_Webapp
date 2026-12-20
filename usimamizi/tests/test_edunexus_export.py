"""Tests for EduNexus TZ CSV exports (teachers & students)."""

import csv
import io
import zipfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from usimamizi.edunexus_export import (
    MAX_ROWS_PER_FILE,
    STUDENTS_HEADER,
    TEACHERS_HEADER,
    build_students_export,
    build_teachers_export,
    normalize_email,
    normalize_gender,
    normalize_phone,
    sanitize_csv_text,
    split_csv_batches,
    split_student_name,
)
from usimamizi.models import Darasa, Mwalimu, Mwanafunzi
from usimamizi.tests.helpers import HOSTS, create_user_with_cheo

User = get_user_model()


def _parse_csv_bytes(raw: bytes) -> tuple[list[str], list[list[str]]]:
    assert raw.startswith(b"\xef\xbb\xbf"), "CSV must begin with UTF-8 BOM"
    text = raw.decode("utf-8-sig")
    assert "\r\n" in text, "CSV must use CRLF line endings"
    # Ensure no bare LF without preceding CR
    assert "\n" not in text.replace("\r\n", ""), "CSV must not contain bare LF"
    rows = list(csv.reader(io.StringIO(text, newline="")))
    return rows[0], rows[1:]


class EduNexusNormalizationUnitTests(TestCase):
    def test_sanitize_csv_text_strips_formula_prefixes(self):
        self.assertEqual(sanitize_csv_text("=SUM(A1:A2)"), "SUM(A1:A2)")
        self.assertEqual(sanitize_csv_text("+cmd|' /C calc'!A0"), "cmd|' /C calc'!A0")
        self.assertEqual(sanitize_csv_text("-2+3"), "2+3")
        self.assertEqual(sanitize_csv_text("@admin"), "admin")
        self.assertEqual(sanitize_csv_text("  =+@-  Ali   Hassan "), "Ali Hassan")
        self.assertEqual(sanitize_csv_text("A" * 200, max_len=100), "A" * 100)

    def test_normalize_gender_all_variants(self):
        for raw in ("M", "ME", "Male", "male", "Kiume", "KIUME", "Mv", "mv", "Mwanamume"):
            self.assertEqual(normalize_gender(raw), "male", raw)
        for raw in ("F", "KE", "Female", "female", "Kike", "KIKE", "Ms", "ms", "Mwanamke"):
            self.assertEqual(normalize_gender(raw), "female", raw)
        for raw in ("", None, "Unknown", "X"):
            self.assertEqual(normalize_gender(raw), "", repr(raw))

    def test_normalize_phone_preserves_valid_and_rejects_invalid(self):
        self.assertEqual(normalize_phone("0754221008"), "0754221008")
        self.assertEqual(normalize_phone("0754 221-008"), "0754221008")
        self.assertEqual(normalize_phone("+255754221008"), "+255754221008")
        self.assertEqual(normalize_phone("+255 (754) 221-008"), "+255754221008")
        # Invalid / formula / out-of-range digit counts
        for bad in ("", None, "123456", "1234567890123456", "abc1234567", "=0754221008", "-0754221008", "+255+754221008"):
            self.assertEqual(normalize_phone(bad), "", repr(bad))

    def test_normalize_email_validation(self):
        self.assertEqual(normalize_email("  Teacher@Example.COM "), "teacher@example.com")
        for bad in ("", None, "not-an-email", "a@b", "+bad@example.com", "a..b@example.com", f"{'a'*175}@ex.com"):
            self.assertEqual(normalize_email(bad), "", repr(bad))

    def test_split_student_name_handles_multi_single_and_formula(self):
        self.assertEqual(split_student_name("Abdul-Rahman Ali Shela"), ("Abdul-Rahman", "Ali Shela"))
        self.assertEqual(split_student_name("Yusuf"), ("Yusuf", "Yusuf"))
        self.assertEqual(split_student_name("=Hassan +Ali"), ("Hassan", "Ali"))
        self.assertEqual(split_student_name("Ali -"), ("Ali", "Ali"))
        self.assertEqual(split_student_name("   "), ("", ""))

    def test_split_csv_batches_respects_max_rows_and_max_bytes(self):
        rows = [[f"First{i}", f"Last{i}", f"MAD-{i:04d}", "Darasa 1", "", "male", ""] for i in range(1, 1006)]
        batches = split_csv_batches(STUDENTS_HEADER, rows, base_filename="madrasa-students-edunexus")
        self.assertEqual(len(batches), 2)
        self.assertEqual(batches[0].filename, "madrasa-students-edunexus-part-1.csv")
        self.assertEqual(batches[0].row_count, MAX_ROWS_PER_FILE)
        self.assertEqual(batches[1].filename, "madrasa-students-edunexus-part-2.csv")
        self.assertEqual(batches[1].row_count, 5)

        h1, r1 = _parse_csv_bytes(batches[0].content)
        h2, r2 = _parse_csv_bytes(batches[1].content)
        self.assertEqual(tuple(h1), STUDENTS_HEADER)
        self.assertEqual(tuple(h2), STUDENTS_HEADER)
        self.assertEqual(len(r1), 1000)
        self.assertEqual(len(r2), 5)

        # Also verify byte limit splitting
        byte_batches = split_csv_batches(
            STUDENTS_HEADER,
            rows[:20],
            base_filename="madrasa-students-edunexus",
            max_rows=1000,
            max_bytes=350,
        )
        self.assertGreater(len(byte_batches), 1)
        for batch in byte_batches:
            self.assertLessEqual(batch.size_bytes, 350)


@HOSTS
class EduNexusExportPermissionsAndViewsTests(TestCase):
    def setUp(self):
        self.mkuu = create_user_with_cheo("mkuu_exp", "Mwalimu Mkuu")
        self.mkuu.first_name = "Sheikh"
        self.mkuu.last_name = "Mkuu"
        self.mkuu.email = "mkuu@madrasa.tz"
        self.mkuu.save()

        self.kawaida = create_user_with_cheo("mwalimu_exp", "Mwalimu wa Kawaida")
        self.kawaida.first_name = "Ali"
        self.kawaida.last_name = "Hassan"
        self.kawaida.email = "Ali.Hassan@Madrasa.TZ"
        self.kawaida.save()
        self.kawaida.mwalimu.namba_ya_simu = "0754 221 008"
        self.kawaida.mwalimu.save()

        self.jaji = create_user_with_cheo("jaji_exp", "Jaji")
        self.jaji.first_name = "Fatma"
        self.jaji.last_name = "Bakari"
        self.jaji.email = "fatma@madrasa.tz"
        self.jaji.save()
        self.jaji.mwalimu.namba_ya_simu = "+255754221009"
        self.jaji.mwalimu.save()

        self.superuser = User.objects.create_superuser("super_exp", "super@madrasa.tz", "pass12345")
        Mwalimu.objects.create(user=self.superuser, cheo="Mwalimu wa Kawaida", namba_ya_simu="0711000001")

        self.office_non_admin = User.objects.create_user("office_exp", password="pass12345")
        perm = Permission.objects.get(codename="add_mwanafunzi")
        self.office_non_admin.user_permissions.add(perm)

        self.darasa1 = Darasa.objects.create(jina="Darasa 1")
        self.darasa2 = Darasa.objects.create(jina="Darasa 2")

    def test_export_endpoints_are_admin_only(self):
        urls = [
            reverse("edunexus_export_walimu"),
            reverse("edunexus_export_walimu_csv"),
            reverse("edunexus_export_wanafunzi"),
            reverse("edunexus_export_wanafunzi_csv"),
        ]
        # Unauthenticated -> login redirect
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, url)

        # Regular teacher, Jaji, and non-admin office staff -> 403
        for username in ("mwalimu_exp", "jaji_exp", "office_exp"):
            self.client.login(username=username, password="pass12345")
            for url in urls:
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 403, f"{username} -> {url}")

        # Buttons hidden on Teachers & Students pages for regular teacher
        self.client.login(username="mwalimu_exp", password="pass12345")
        self.assertNotContains(self.client.get(reverse("orodha_walimu")), "Export Teachers CSV (EduNexus)")
        self.assertNotContains(self.client.get(reverse("orodha_wanafunzi")), "Export Students CSV (EduNexus)")

        # Mwalimu Mkuu and superuser -> 200 and buttons visible
        for username in ("mkuu_exp", "super_exp"):
            self.client.login(username=username, password="pass12345")
            for url in urls:
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200, f"{username} -> {url}")
            self.assertContains(self.client.get(reverse("orodha_walimu")), "Export Teachers CSV (EduNexus)")
            self.assertContains(self.client.get(reverse("orodha_wanafunzi")), "Export Students CSV (EduNexus)")

    def test_teachers_export_mapping_filtering_and_warnings(self):
        # Active teacher missing email -> skipped with warning
        no_email = create_user_with_cheo("no_email_mw", "Mwalimu wa Kawaida")
        no_email.first_name = "Musa"
        no_email.last_name = "Juma"
        no_email.save()

        # Inactive teacher -> skipped
        inactive = create_user_with_cheo("inactive_mw", "Mwalimu wa Kawaida")
        inactive.first_name = "Zamani"
        inactive.last_name = "Mwalimu"
        inactive.email = "zamani@madrasa.tz"
        inactive.is_active = False
        inactive.save()

        # Duplicate phone (matches kawaida's 0754221008 via +255754221008) & formula name
        dup_phone = create_user_with_cheo("dup_phone_mw", "Mwalimu wa Kawaida")
        dup_phone.first_name = "=Salim"
        dup_phone.last_name = "Omar"
        dup_phone.email = "salim@madrasa.tz"
        dup_phone.save()
        dup_phone.mwalimu.namba_ya_simu = "+255754221008"
        dup_phone.mwalimu.save()

        # Duplicate email (case-insensitive) -> skipped
        dup_email = create_user_with_cheo("dup_email_mw", "Mwalimu wa Kawaida")
        dup_email.first_name = "Dup"
        dup_email.last_name = "Email"
        dup_email.email = "FATMA@MADRASA.TZ"
        dup_email.save()

        self.client.login(username="mkuu_exp", password="pass12345")

        # Preview page shows warning with missing-email teacher name
        preview = self.client.get(reverse("edunexus_export_walimu"))
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "Musa Juma")
        self.assertContains(preview, "Full Name,Role,Email,Phone")

        # CSV download
        resp = self.client.get(reverse("edunexus_export_walimu_csv"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Disposition"], 'attachment; filename="madrasa-teachers-edunexus.csv"')
        header, rows = _parse_csv_bytes(resp.content)
        self.assertEqual(tuple(header), TEACHERS_HEADER)

        # Only Ali Hassan (teacher), Fatma Bakari (academic_master), Salim Omar (teacher, blank dup phone)
        self.assertEqual(
            rows,
            [
                ["Ali Hassan", "teacher", "ali.hassan@madrasa.tz", "0754221008"],
                ["Fatma Bakari", "academic_master", "fatma@madrasa.tz", "+255754221009"],
                ["Salim Omar", "teacher", "salim@madrasa.tz", ""],
            ],
        )

    def test_students_export_utf8_quoting_normalization_and_class_notice(self):
        # Active students with UTF-8, quotes, commas, single name, formula prefix, and various genders
        s1 = Mwanafunzi.objects.create(
            jina_kamili='Amina "Umm" Kassim, Jr.',
            namba_ya_usajili="MR-001",
            jinsia="KE",
            darasa=self.darasa1,
        )
        Mwanafunzi.objects.create(
            jina_kamili="=Yusuf",
            namba_ya_usajili="MR-002",
            jinsia="ME",
            darasa=self.darasa1,
        )
        Mwanafunzi.objects.create(
            jina_kamili="Maulid Shabaan — أحمد",
            namba_ya_usajili="",
            jinsia="ME",
            darasa=self.darasa2,
        )
        # Archived student -> excluded
        archived = Mwanafunzi.objects.create(
            jina_kamili="Mwanafunzi Aliyehifadhiwa",
            namba_ya_usajili="MR-999",
            jinsia="ME",
            darasa=self.darasa1,
        )
        archived.archive("Amehama")

        # Student missing class -> excluded & shown in warning
        Mwanafunzi.objects.create(
            jina_kamili="Bila Darasa",
            namba_ya_usajili="MR-050",
            jinsia="KE",
            darasa=None,
        )

        self.client.login(username="mkuu_exp", password="pass12345")

        # Preview page shows unique Class list and skipped student warning
        preview = self.client.get(reverse("edunexus_export_wanafunzi"))
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "Darasa 1")
        self.assertContains(preview, "Darasa 2")
        self.assertContains(preview, "Bila Darasa")

        # Download full CSV
        resp = self.client.get(reverse("edunexus_export_wanafunzi_csv"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Disposition"], 'attachment; filename="madrasa-students-edunexus.csv"')
        header, rows = _parse_csv_bytes(resp.content)
        self.assertEqual(tuple(header), STUDENTS_HEADER)
        self.assertNotIn("Role", header)
        self.assertEqual(len(rows), 3)

        by_adm = {r[2]: r for r in rows}
        self.assertEqual(
            by_adm["MR-001"],
            ["Amina", '"Umm" Kassim, Jr.', "MR-001", "Darasa 1", "", "female", ""],
        )
        self.assertEqual(
            by_adm["MR-002"],
            ["Yusuf", "Yusuf", "MR-002", "Darasa 1", "", "male", ""],
        )
        # Third student (Maulid Shabaan — أحمد) received auto-generated unique admission number
        other = [r for r in rows if r[0] == "Maulid"][0]
        self.assertEqual(other[1], "Shabaan — أحمد")
        self.assertEqual(other[3], "Darasa 2")
        self.assertEqual(other[5], "male")
        self.assertEqual(other[6], "")
        self.assertTrue(len(other[2]) >= 1)

        # Class filter exports only Darasa 1
        filtered = self.client.get(
            f"{reverse('edunexus_export_wanafunzi_csv')}?darasa={self.darasa1.id}"
        )
        self.assertEqual(filtered.status_code, 200)
        _, f_rows = _parse_csv_bytes(filtered.content)
        self.assertEqual(len(f_rows), 2)
        self.assertTrue(all(r[3] == "Darasa 1" for r in f_rows))

        # Verify raw bytes used RFC 4180 double-quote escaping ("" inside quoted field)
        self.assertIn(b'"""Umm"" Kassim, Jr."', resp.content)
        self.assertIsNotNone(s1.id)

    def test_students_missing_and_case_insensitive_duplicate_admission_generation(self):
        # Construct in-memory student objects to test missing and case-insensitive duplicate admission numbers
        s_a = Mwanafunzi(id=1, jina_kamili="Alpha One", namba_ya_usajili="", jinsia="M", darasa=self.darasa1)
        s_b = Mwanafunzi(id=2, jina_kamili="Beta Two", namba_ya_usajili="MAD-0001", jinsia="F", darasa=self.darasa1)
        s_c = Mwanafunzi(id=3, jina_kamili="Gamma Three", namba_ya_usajili="mad-0001", jinsia="Kike", darasa=self.darasa1)

        export = build_students_export([s_a, s_b, s_c])
        admissions = [r[2] for r in export.rows]
        # All case-insensitively unique, and s_b kept its real MAD-0001
        self.assertEqual(len({a.lower() for a in admissions}), 3)
        self.assertIn("MAD-0001", admissions)
        self.assertEqual(export.rows[1][2], "MAD-0001")
        self.assertEqual(export.rows[0][5], "male")
        self.assertEqual(export.rows[1][5], "female")
        self.assertEqual(export.rows[2][5], "female")

    def test_students_over_1000_rows_splits_into_parts_and_zip(self):
        Mwanafunzi.objects.bulk_create(
            [
                Mwanafunzi(
                    jina_kamili=f"Mwanafunzi Test {i:04d}",
                    namba_ya_usajili=f"MR-{i:04d}",
                    jinsia="ME" if i % 2 == 0 else "KE",
                    darasa=self.darasa1,
                )
                for i in range(1, 1006)
            ]
        )
        self.client.login(username="mkuu_exp", password="pass12345")

        # Preview shows 2 parts
        preview = self.client.get(reverse("edunexus_export_wanafunzi"))
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "madrasa-students-edunexus-part-1.csv")
        self.assertContains(preview, "madrasa-students-edunexus-part-2.csv")

        # Part 1 -> 1000 rows
        p1 = self.client.get(f"{reverse('edunexus_export_wanafunzi_csv')}?part=1")
        self.assertEqual(p1.status_code, 200)
        self.assertEqual(p1["Content-Disposition"], 'attachment; filename="madrasa-students-edunexus-part-1.csv"')
        h1, r1 = _parse_csv_bytes(p1.content)
        self.assertEqual(tuple(h1), STUDENTS_HEADER)
        self.assertEqual(len(r1), 1000)

        # Part 2 -> 5 rows
        p2 = self.client.get(f"{reverse('edunexus_export_wanafunzi_csv')}?part=2")
        self.assertEqual(p2.status_code, 200)
        self.assertEqual(p2["Content-Disposition"], 'attachment; filename="madrasa-students-edunexus-part-2.csv"')
        h2, r2 = _parse_csv_bytes(p2.content)
        self.assertEqual(tuple(h2), STUDENTS_HEADER)
        self.assertEqual(len(r2), 5)

        # Invalid part -> 404
        self.assertEqual(
            self.client.get(f"{reverse('edunexus_export_wanafunzi_csv')}?part=3").status_code,
            404,
        )

        # No part param -> ZIP bundle containing both CSV parts
        bundle = self.client.get(reverse("edunexus_export_wanafunzi_csv"))
        self.assertEqual(bundle.status_code, 200)
        self.assertEqual(bundle["Content-Type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(bundle.content)) as zf:
            self.assertEqual(
                sorted(zf.namelist()),
                [
                    "madrasa-students-edunexus-part-1.csv",
                    "madrasa-students-edunexus-part-2.csv",
                ],
            )
            _, zr1 = _parse_csv_bytes(zf.read("madrasa-students-edunexus-part-1.csv"))
            _, zr2 = _parse_csv_bytes(zf.read("madrasa-students-edunexus-part-2.csv"))
            self.assertEqual(len(zr1), 1000)
            self.assertEqual(len(zr2), 5)

    def test_mwalimu_edit_form_saves_email_for_export(self):
        teacher = create_user_with_cheo("add_email_mw", "Mwalimu wa Kawaida")
        self.client.login(username="mkuu_exp", password="pass12345")
        resp = self.client.post(
            reverse("hariri_mwalimu", kwargs={"mwalimu_id": teacher.mwalimu.id}),
            {
                "first_name": "Khamis",
                "last_name": "Said",
                "email": "Khamis.Said@Madrasa.TZ",
                "cheo": "Mwalimu wa Kawaida",
                "namba_ya_simu": "0777888999",
                "is_active": "on",
            },
        )
        self.assertEqual(resp.status_code, 302)
        teacher.refresh_from_db()
        self.assertEqual(teacher.email, "khamis.said@madrasa.tz")

        export = build_teachers_export([teacher.mwalimu])
        self.assertEqual(
            export.rows,
            [("Khamis Said", "teacher", "khamis.said@madrasa.tz", "0777888999")],
        )

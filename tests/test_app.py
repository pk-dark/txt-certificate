"""Tests for the Certificate Portal Flask application."""

import io
import tempfile
import unittest
from pathlib import Path

from app import create_app


class CertificatePortalTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "ADMIN_PASSWORD": "test-password",
                "DATABASE": str(Path(self.tmp_dir.name) / "test.db"),
                "UPLOAD_FOLDER": str(Path(self.tmp_dir.name) / "uploads"),
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_upload_requires_admin_auth(self):
        resp = self.client.post(
            "/api/admin/upload",
            data={
                "student_name": "Arun",
                "certificate_file": (io.BytesIO(b"%PDF-1.4"), "cert.pdf"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 401)

    def test_admin_upload_generates_id_and_student_lookup_works(self):
        login_resp = self.client.post(
            "/api/admin/login", json={"password": "test-password"}
        )
        self.assertEqual(login_resp.status_code, 200)

        upload_resp = self.client.post(
            "/api/admin/upload",
            data={
                "student_name": "Priya",
                "course_name": "Python Basics",
                "issue_date": "2026-12-24",
                "certificate_file": (io.BytesIO(b"fake-pdf-bytes"), "priya.pdf"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(upload_resp.status_code, 201)
        cert = upload_resp.get_json()["certificate"]
        cert_id = cert["cert_id"]
        self.assertTrue(cert_id.startswith("TXT-"))

        # Student lookup (case-insensitive)
        lookup_resp = self.client.get(f"/api/certificate/{cert_id.lower()}")
        self.assertEqual(lookup_resp.status_code, 200)
        self.assertEqual(lookup_resp.get_json()["certificate"]["student_name"], "Priya")

        # File download
        file_resp = self.client.get(f"/files/{cert_id}?download=1")
        self.assertEqual(file_resp.status_code, 200)
        self.assertEqual(file_resp.data, b"fake-pdf-bytes")
        file_resp.close()

        # QR code PNG generation
        qr_resp = self.client.get(
            f"/api/admin/certificates/{cert_id}/qr?base_url=https://certs.example.com"
        )
        self.assertEqual(qr_resp.status_code, 200)
        self.assertEqual(qr_resp.mimetype, "image/png")
        self.assertTrue(qr_resp.data.startswith(b"\x89PNG\r\n\x1a\n"))
        qr_resp.close()

        # Replace dummy certificate file while keeping the same TXT ID
        replace_resp = self.client.post(
            f"/api/admin/certificates/{cert_id}/replace",
            data={"certificate_file": (io.BytesIO(b"final-qr-pdf"), "priya-final.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(replace_resp.status_code, 200)
        self.assertEqual(replace_resp.get_json()["certificate"]["cert_id"], cert_id)

        updated_file_resp = self.client.get(f"/files/{cert_id}?download=1")
        self.assertEqual(updated_file_resp.status_code, 200)
        self.assertEqual(updated_file_resp.data, b"final-qr-pdf")
        updated_file_resp.close()

        # Delete certificate
        del_resp = self.client.delete(f"/api/admin/certificates/{cert_id}")
        self.assertEqual(del_resp.status_code, 200)

        missing_resp = self.client.get(f"/api/certificate/{cert_id}")
        self.assertEqual(missing_resp.status_code, 404)

    def test_student_page_hides_admin_link_and_admin_route_still_works(self):
        home_resp = self.client.get("/")
        self.assertEqual(home_resp.status_code, 200)
        self.assertNotIn(b"/admin", home_resp.data)
        self.assertNotIn(b"Admin Panel", home_resp.data)

        admin_resp = self.client.get("/admin")
        self.assertEqual(admin_resp.status_code, 200)

    def test_two_step_generate_id_qr_then_upload_file(self):
        self.client.post("/api/admin/login", json={"password": "test-password"})

        # Step 1: Generate ID & QR from metadata only (no file yet)
        create_resp = self.client.post(
            "/api/admin/certificates",
            json={
                "student_name": "Meena",
                "course_name": "Data Science",
                "issue_date": "2026-12-24",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        cert = create_resp.get_json()["certificate"]
        cert_id = cert["cert_id"]
        self.assertTrue(cert_id.startswith("TXT-"))
        self.assertFalse(cert["has_file"])

        # Student lookup before file upload shows metadata and pending status
        lookup_before = self.client.get(f"/api/certificate/{cert_id}")
        self.assertEqual(lookup_before.status_code, 200)
        self.assertFalse(lookup_before.get_json()["certificate"]["has_file"])
        self.assertEqual(self.client.get(f"/files/{cert_id}").status_code, 404)

        # QR PNG available immediately
        qr_resp = self.client.get(f"/api/admin/certificates/{cert_id}/qr")
        self.assertEqual(qr_resp.status_code, 200)
        self.assertEqual(qr_resp.mimetype, "image/png")
        qr_resp.close()

        # Step 2: Upload final certificate file containing the ID & QR
        attach_resp = self.client.post(
            f"/api/admin/certificates/{cert_id}/file",
            data={"certificate_file": (io.BytesIO(b"meena-cert-pdf"), "meena.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(attach_resp.status_code, 200)
        self.assertTrue(attach_resp.get_json()["certificate"]["has_file"])

        file_resp = self.client.get(f"/files/{cert_id}?download=1")
        self.assertEqual(file_resp.status_code, 200)
        self.assertEqual(file_resp.data, b"meena-cert-pdf")
        file_resp.close()


if __name__ == "__main__":
    unittest.main()

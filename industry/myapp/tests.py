import os
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from .models import InspectionResult, Login, Organization, ProductImage


class AutomatedMLInspectionTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)

        self.org_user = Login.objects.create_user(
            username="orguser", password="password123", usertype="Organization"
        )
        self.org = Organization.objects.create(
            login=self.org_user,
            organization_name="Test Foundry",
            email="foundry@example.com",
            phone="1234567890",
            address="100 Industrial Way",
            industry_type="Metallurgy",
        )
        self.admin_user = Login.objects.create_user(
            username="adminuser", password="password123", usertype="Admin", is_superuser=True
        )

        self.project_root = Path(settings.BASE_DIR).parent
        self.defective_img_path = self.project_root / "test.jpg"
        ok_dir = self.project_root / "dataset" / "val" / "non_defective"
        ok_files = sorted(ok_dir.iterdir())
        self.non_defective_img_path = ok_files[0]

    def _upload(self, client, img_path, product_name="Valve A", batch_id="B-101"):
        with open(img_path, "rb") as f:
            upload = SimpleUploadedFile(
                img_path.name, f.read(), content_type="image/jpeg"
            )
        return client.post(
            "/upload-image/",
            {"product_name": product_name, "batch_id": batch_id, "image": upload},
        )

    def test_org_upload_defective_and_admin_sees_details(self):
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            org_client = Client()
            self.assertTrue(org_client.login(username="orguser", password="password123"))

            response = self._upload(org_client, self.defective_img_path, "Cast Gear", "BATCH-DEF-1")
            result = InspectionResult.objects.get()
            self.assertRedirects(response, f"/result-detail/{result.id}/")
            self.assertEqual(result.verdict, "Defective")
            self.assertGreater(result.confidence_score, 0.8)
            self.assertTrue(result.model_version)
            self.assertIsNotNone(result.processing_time_ms)

            # User sees the ML result directly on result-detail, history, and org-home
            detail_resp = org_client.get(f"/result-detail/{result.id}/")
            self.assertEqual(detail_resp.status_code, 200)
            self.assertContains(detail_resp, "DEFECTIVE PRODUCT DETECTED")
            self.assertContains(detail_resp, "Cast Gear")

            hist_resp = org_client.get("/inspection-history/")
            self.assertEqual(hist_resp.status_code, 200)
            self.assertContains(hist_resp, "Cast Gear")

            org_home_resp = org_client.get("/org-home/")
            self.assertEqual(org_home_resp.status_code, 200)
            self.assertContains(org_home_resp, "Cast Gear")

            # Admin can see test details and ML result
            admin_client = Client()
            self.assertTrue(admin_client.login(username="adminuser", password="password123"))

            admin_home_resp = admin_client.get("/admin-home/")
            self.assertEqual(admin_home_resp.status_code, 200)
            self.assertContains(admin_home_resp, "Test Foundry")
            self.assertContains(admin_home_resp, "Cast Gear")

            admin_list_resp = admin_client.get("/admin-inspections/?verdict=Defective")
            self.assertEqual(admin_list_resp.status_code, 200)
            self.assertContains(admin_list_resp, "BATCH-DEF-1")

            admin_detail_resp = admin_client.get(f"/admin-inspection-detail/{result.id}/")
            self.assertEqual(admin_detail_resp.status_code, 200)
            self.assertContains(admin_detail_resp, "Test Foundry")
            self.assertContains(admin_detail_resp, "DEFECTIVE")
            self.assertContains(admin_detail_resp, result.model_version)

    def test_org_upload_non_defective(self):
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            org_client = Client()
            self.assertTrue(org_client.login(username="orguser", password="password123"))

            response = self._upload(org_client, self.non_defective_img_path, "Clean Rotor", "BATCH-OK-2")
            result = InspectionResult.objects.get()
            self.assertRedirects(response, f"/result-detail/{result.id}/")
            self.assertEqual(result.verdict, "Non-Defective")
            self.assertGreater(result.confidence_score, 0.8)

            detail_resp = org_client.get(f"/result-detail/{result.id}/")
            self.assertEqual(detail_resp.status_code, 200)
            self.assertContains(detail_resp, "NON-DEFECTIVE (QUALITY PASSED)")

    def test_run_ml_on_legacy_pending_record(self):
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            with open(self.defective_img_path, "rb") as f:
                upload = SimpleUploadedFile("legacy.jpg", f.read(), content_type="image/jpeg")
            pi = ProductImage.objects.create(
                organization=self.org, image=upload, product_name="Legacy Part", batch_id="LEGACY-1"
            )
            res = InspectionResult.objects.create(
                product_image=pi, organization=self.org, verdict="Pending", confidence_score=0.0
            )

            admin_client = Client()
            self.assertTrue(admin_client.login(username="adminuser", password="password123"))
            post_resp = admin_client.post(f"/run-ml-inspection/{res.id}/")
            self.assertEqual(post_resp.status_code, 302)

            res.refresh_from_db()
            self.assertEqual(res.verdict, "Defective")
            self.assertGreater(res.confidence_score, 0.8)

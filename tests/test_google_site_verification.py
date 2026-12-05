import unittest

import app as flask_app


class GoogleSiteVerificationTests(unittest.TestCase):
    def test_verification_file_is_served_at_google_requested_path(self):
        response = flask_app.app.test_client().get("/google6a736f994fb30e1b.html")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_data(as_text=True),
            "google-site-verification: google6a736f994fb30e1b.html",
        )
        response.close()

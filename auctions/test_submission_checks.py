from io import BytesIO
from unittest.mock import patch

import requests
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, override_settings
from PIL import Image

from .submission_checks import validate_submission


def photo():
    stream = BytesIO()
    Image.new("RGB", (2, 2)).save(stream, "JPEG")
    return SimpleUploadedFile("image.jpg", stream.getvalue(), content_type="image/jpeg")


@override_settings(RECAPTCHA_SECRET_KEY="test")
class SubmissionChecks(SimpleTestCase):
    @patch("auctions.submission_checks.requests.post")
    def test_validation_before_planfix(self, verify):
        factory = RequestFactory()

        def submit(data):
            request = factory.post("/submit/", data)
            self.addCleanup(request.close)
            return validate_submission(request)

        token = {"g-recaptcha-response": "test"}
        valid = {"success": True, "hostname": "auction.bonart.kz"}
        verify.return_value.json.return_value = valid
        for data in [
            token,
            {"painting": photo()},
            {**token, "painting": photo(), "extra": [photo() for _ in range(6)]},
            {**token, "painting": SimpleUploadedFile("big.jpg", b"x" * 5242881)},
        ]:
            with self.assertRaises(ValidationError):
                submit(data)
        verify.assert_not_called()
        for kind in ("painting", "back", "signature", "extra"):
            data = {**token, "painting": photo(), kind: SimpleUploadedFile("bad.jpg", b"bad")}
            with self.assertRaises(ValidationError):
                submit(data)
        for result in [{"success": False}, {"success": True, "hostname": "example.org"}]:
            verify.return_value.json.return_value = result
            with self.assertRaises(ValidationError):
                submit({**token, "painting": photo()})
        verify.side_effect = requests.Timeout()
        with self.assertRaises(ValidationError):
            submit({**token, "painting": photo()})
        verify.side_effect = None
        verify.return_value.json.return_value = valid
        for extras in [[], [photo(), photo()]]:
            data = {**token, "painting": photo(), "extra": extras}
            images = submit(data)
            self.assertEqual([k for k, _ in images], ["painting"] + ["extra"] * len(extras))

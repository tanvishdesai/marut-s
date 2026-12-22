from django.contrib.auth.models import User
from django.core import mail
from django.urls import reverse

from .base import ShopTestCase

ADDRESS = {
    "full_name": "Asha P", "phone": "9876543210", "line1": "1 Test Road", "line2": "",
    "city": "Surat", "state": "Gujarat", "pincode": "395001",
}  # fmt: skip


class AccountTests(ShopTestCase):
    def signup(self, **changes):
        data = {
            "first_name": "New", "username": "newbie", "email": "new@example.com",
            "password1": "s3cure-Passw0rd", "password2": "s3cure-Passw0rd", **changes,
        }  # fmt: skip
        return self.client.post(reverse("accounts:signup"), data)

    def test_signup_makes_a_plain_customer_and_logs_in(self):
        self.signup(is_staff="on", is_superuser="on")
        user = User.objects.get(username="newbie")
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_duplicate_email_is_refused(self):
        self.assertContains(self.signup(email="ASHA@example.com"), "already exists")

    def test_signup_does_not_redirect_to_other_sites(self):
        self.assertRedirects(self.signup(next="https://evil.example/"), reverse("store:product_list"))

    def test_cart_survives_signup(self):
        self.client.post(reverse("store:add_to_cart", args=[self.mug.pk]))
        self.signup()
        self.assertEqual(self.client.session["cart"], {str(self.mug.pk): 1})

    def test_address_checks(self):
        self.client.force_login(self.user)
        url = reverse("accounts:addresses")
        self.assertContains(self.client.post(url, {**ADDRESS, "phone": "123"}), "10-digit")
        self.assertContains(self.client.post(url, {**ADDRESS, "pincode": "000000"}), "6-digit")
        self.client.post(url, ADDRESS)
        self.assertEqual(self.user.addresses.count(), 2)

    def test_cannot_delete_someone_elses_address(self):
        self.client.force_login(self.other)
        url = reverse("accounts:delete_address", args=[self.address.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(self.user.addresses.exists())

    def test_password_reset_works_end_to_end(self):
        self.client.post(reverse("accounts:password_reset"), {"email": "asha@example.com"})
        link = next(w for w in mail.outbox[0].body.split() if w.startswith("http"))
        page = self.client.get(link, follow=True)
        self.client.post(
            page.request["PATH_INFO"],
            {"new_password1": "an0ther-Passw0rd", "new_password2": "an0ther-Passw0rd"},
        )
        self.assertTrue(self.client.login(username="asha", password="an0ther-Passw0rd"))

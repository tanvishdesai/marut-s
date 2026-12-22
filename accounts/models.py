from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

STATES = [
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar",
    "Chandigarh", "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa",
    "Gujarat", "Haryana", "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka",
    "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
    "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
    "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
]  # fmt: skip


class Address(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="addresses")
    full_name = models.CharField(max_length=120)
    phone = models.CharField(
        max_length=10,
        validators=[RegexValidator(r"^[6-9]\d{9}$", "Enter a 10-digit Indian mobile number.")],
    )
    line1 = models.CharField("Address line 1", max_length=160)
    line2 = models.CharField("Address line 2", max_length=160, blank=True)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=60, choices=[(s, s) for s in STATES], default="Gujarat")
    pincode = models.CharField(
        "PIN code",
        max_length=6,
        validators=[RegexValidator(r"^[1-9]\d{5}$", "Enter a 6-digit PIN code.")],
    )

    class Meta:
        ordering = ["-id"]
        verbose_name_plural = "addresses"

    def __str__(self):
        return f"{self.full_name}, {self.city} {self.pincode}"

    def as_text(self):
        lines = [self.line1, self.line2, f"{self.city}, {self.state} {self.pincode}"]
        return "\n".join(line for line in lines if line)

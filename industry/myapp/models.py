from django.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator


class Login(AbstractUser):
    usertype = models.CharField(max_length=50)  # Admin / Inspector / Organization
    viewpassword = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.username


class Organization(models.Model):
    login = models.OneToOneField(Login, on_delete=models.CASCADE)
    organization_name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    address = models.TextField()
    industry_type = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["organization_name"]

    def __str__(self):
        return self.organization_name


class DefectType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ProductImage(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    image = models.ImageField(upload_to="inspections/%Y/%m/")
    product_name = models.CharField(max_length=150, blank=True)
    batch_id = models.CharField(max_length=100, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.organization} - {self.product_name or 'Unnamed product'}"


class InspectionResult(models.Model):
    product_image = models.OneToOneField(ProductImage, on_delete=models.CASCADE)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    verdict = models.CharField(max_length=30, default="Pending")  # Pending / Defective / Non-Defective
    confidence_score = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(1)]
    )
    defect_type = models.ForeignKey(
        DefectType, on_delete=models.SET_NULL, null=True, blank=True
    )
    model_version = models.CharField(max_length=50, blank=True)
    processing_time_ms = models.PositiveIntegerField(null=True, blank=True)
    inspected_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-inspected_date"]

    @property
    def confidence_percent(self):
        return round((self.confidence_score or 0.0) * 100, 1)

    def __str__(self):
        return f"{self.organization} - {self.verdict}"


class QualityThreshold(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    max_defect_rate = models.FloatField(validators=[MinValueValidator(0)])
    year = models.IntegerField()

    class Meta:
        ordering = ["-year"]
        unique_together = ("organization", "year")

    def __str__(self):
        return f"{self.organization} - {self.year}"


class InspectionReport(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    total_inspected = models.PositiveIntegerField(validators=[MinValueValidator(0)])
    total_defective = models.PositiveIntegerField(validators=[MinValueValidator(0)])
    defect_rate = models.FloatField(validators=[MinValueValidator(0)])
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self):
        return f"{self.organization} report - {self.generated_at.date()}"
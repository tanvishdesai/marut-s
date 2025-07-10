from django.core.management.base import BaseCommand
from django.core.files import File
from store.models import Product
import os
from django.conf import settings

class Command(BaseCommand):
    help = 'Set up product images from media/products folder'

    def handle(self, *args, **options):
        # Get the media/products directory
        products_dir = os.path.join(settings.MEDIA_ROOT, 'products')
        
        if not os.path.exists(products_dir):
            self.stdout.write(
                self.style.ERROR(f'Directory {products_dir} does not exist')
            )
            return

        # Get all image files
        image_files = [f for f in os.listdir(products_dir) 
                      if f.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp'))]
        
        self.stdout.write(f'Found {len(image_files)} image files')

        # Get or create products
        products = Product.objects.all()
        
        if not products.exists():
            # Create sample products if none exist
            sample_products = [
                {
                    'name': 'Sample Product 1',
                    'price': 29.99,
                    'description': 'This is a sample product description for product 1.'
                },
                {
                    'name': 'Sample Product 2', 
                    'price': 49.99,
                    'description': 'This is a sample product description for product 2.'
                },
                {
                    'name': 'Sample Product 3',
                    'price': 19.99,
                    'description': 'This is a sample product description for product 3.'
                }
            ]
            
            for i, product_data in enumerate(sample_products):
                if i < len(image_files):
                    product = Product.objects.create(**product_data)
                    # Assign image to product
                    image_path = f'products/{image_files[i]}'
                    product.image = image_path
                    product.save()
                    self.stdout.write(
                        self.style.SUCCESS(f'Created product "{product.name}" with image {image_files[i]}')
                    )
        else:
            # Assign images to existing products
            for i, product in enumerate(products):
                if i < len(image_files) and not product.image:
                    image_path = f'products/{image_files[i]}'
                    product.image = image_path
                    product.save()
                    self.stdout.write(
                        self.style.SUCCESS(f'Assigned image {image_files[i]} to product "{product.name}"')
                    )

        self.stdout.write(
            self.style.SUCCESS('Successfully set up product images!')
        ) 
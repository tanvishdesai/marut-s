Of course. Here is the updated `task.md` file with the new Milestone 5, which focuses on enhancing the frontend with a base layout, product images, and basic styling to create a more professional appearance.

--- START OF FILE task.md ---

### Purpose
This document tracks the high-level tasks, backlog, and sub-tasks required to build a minimal ecommerce prototype. The goal is to meet the project requirements (Django backend, full payment integration) with the least amount of complexity.

### Core Technologies
*   **Backend:** Django
*   **Payment Gateway:** Stripe (using Stripe Checkout for simplicity)
*   **Database:** SQLite (default for Django, perfect for a prototype)

---

## Milestone 1: Basic Django Project Setup

The goal here is to get a running Django project that can serve a page.

*   [ ] Initialize a new Git repository.
*   [ ] Set up a Python virtual environment.
*   [ ] Install Django: `pip install django`.
*   [ ] Create a new Django project: `django-admin startproject core .`
*   [ ] Create a new Django app for the store: `python manage.py startapp store`.
*   [ ] Add the `store` app to `INSTALLED_APPS` in `core/settings.py`.
*   [ ] Run initial migrations: `python manage.py migrate`.
*   [ ] Create a superuser to access the admin panel: `python manage.py createsuperuser`.
*   [ ] Verify the setup by running the development server: `python manage.py runserver`.

---

## Milestone 2: Product Display

The goal is to be able to add products via the admin panel and display them on the site. No cart, no purchasing yet.

*   [ ] **Model:** In `store/models.py`, create a simple `Product` model.
    *   `name` (CharField)
    *   `price` (DecimalField)
    *   `description` (TextField)
*   [ ] **Admin:** Register the `Product` model in `store/admin.py` so you can manage products from the admin dashboard (`/admin`).
*   [ ] **Data:** Use the admin panel to add 2-3 sample products.
*   [ ] **Views:** In `store/views.py`, create two views:
    *   `product_list_view`: Fetches all `Product` objects from the database.
    *   `product_detail_view`: Fetches a single `Product` by its ID.
*   [ ] **URLs:** In `store/urls.py` (you'll need to create this file) and the main `core/urls.py`, wire up URLs for the two new views.
*   [ ] **Templates:** Create two basic HTML files in `store/templates/store/`:
    *   `product_list.html`: Loops through products and displays their name and price. Each product should link to its detail page.
    *   `product_detail.html`: Displays the name, description, and price of a single product. This page will eventually have the "Add to Cart" button.

---

## Milestone 3: Simple Session-Based Shopping Cart

The goal is to allow users to add items to a temporary cart. We will use Django's session framework to avoid creating database models for the cart, which is perfect for a simple prototype.

*   [ ] **View:** Create an `add_to_cart` view in `store/views.py`.
    *   This view will take a `product_id` as an argument.
    *   It will get the cart from `request.session`. If no cart exists, it will create an empty one (a dictionary).
    *   It will add the product's ID to the session cart.
    *   It will redirect the user to the cart view page.
*   [ ] **View:** Create a `cart_view` in `store/views.py`.
    *   This view will retrieve the cart from the session.
    *   It will fetch the full `Product` objects from the database using the IDs stored in the session.
    *   It will calculate the total price.
    *   It will render a `cart.html` template.
*   [ ] **Templates:**
    *   Add a simple form with an "Add to Cart" button to `product_detail.html`. This form should POST to the `add_to_cart` URL.
    *   Create `cart.html` to display the items in the cart, the total price, and a "Proceed to Checkout" button.

---

## Milestone 4: Stripe Payment Integration

This is the main requirement. We will integrate Stripe Checkout, which redirects the user to a secure, Stripe-hosted page to complete the payment.

*   [ ] **Stripe Account:**
    *   Create a free Stripe developer account.
    *   Find your **Test API Keys** (Publishable Key and Secret Key) in the dashboard.
*   [ ] **Setup:**
    *   Install the Stripe Python library: `pip install stripe`.
    *   Add your Stripe Test API keys to `core/settings.py`.
        *   `STRIPE_PUBLISHABLE_KEY = "pk_test_..."`
        *   `STRIPE_SECRET_KEY = "sk_test_..."`
*   [ ] **Checkout View:** Create a `create_checkout_session` view in `store/views.py`.
    *   This view will be triggered by the "Proceed to Checkout" button in the cart.
    *   It will retrieve the cart items from the session.
    *   It will create a list of `line_items` in the format Stripe requires (name, price, quantity).
    *   It will use the `stripe` library to call `stripe.checkout.Session.create()`.
    *   In this call, you must provide:
        *   `line_items`
        *   `mode: 'payment'`
        *   `success_url`: A URL on your site where Stripe will redirect on success (e.g., `/payment-success/`).
        *   `cancel_url`: A URL for when the user cancels (`/payment-cancelled/`).
    *   The view will then redirect the user to the `session.url` returned by the Stripe API call.
*   [ ] **Success/Cancel Views & Templates:**
    *   Create a simple `payment_success_view` and a `payment_cancelled_view`.
    *   The success view should clear the shopping cart from the session: `del request.session['cart']`.
    *   Create corresponding templates (`payment_success.html` and `payment_cancelled.html`) with simple confirmation messages.
*   [ ] **URLs:** Wire up all new URLs for the checkout session and the success/cancel pages.

---

## Milestone 5: Frontend Enhancements & Product Images

The goal is to enhance the user interface with basic styling, a consistent layout (header/footer), and product images to create a more professional and recognizable e-commerce experience.

*   [ ] **Product Images Setup:**
    *   Install the Pillow library for image processing: `pip install Pillow`.
    *   In `store/models.py`, add an `ImageField` to the `Product` model: `image = models.ImageField(upload_to='products/')`.
    *   Run migrations to apply the model change: `python manage.py makemigrations` and `python manage.py migrate`.
*   [ ] **Media File Configuration:** To serve user-uploaded images in development:
    *   In `core/settings.py`, add `MEDIA_URL = '/media/'` and `MEDIA_ROOT = BASE_DIR / 'media'`.
    *   In `core/urls.py`, add the necessary URL pattern for serving media files:
        ```python
        from django.conf import settings
        from django.conf.urls.static import static

        # Add this at the end of the file, after urlpatterns
        if settings.DEBUG:
            urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
        ```
*   [ ] **Data:** Go to the admin panel and edit your sample products to upload an image for each one.
*   [ ] **Base Template:**
    *   Create a `base.html` in `store/templates/store/`. This will contain the main HTML structure, header, footer, and a content block.
    *   The `<body>` of `base.html` should include a header (e.g., a `<nav>`), a `{% block content %}{% endblock %}`, and a footer (e.g., a `<footer>`).
*   [ ] **Template Inheritance:**
    *   Modify `product_list.html`, `product_detail.html`, `cart.html`, and the payment status pages to inherit from the base template.
    *   Start each file with `{% extends 'store/base.html' %}`.
    *   Wrap the unique page content in `{% block content %}...{% endblock %}`.
*   [ ] **Update Templates to Show Images:**
    *   In `product_list.html` and `product_detail.html`, add an `<img>` tag to display the product image: `<img src="{{ product.image.url }}" alt="{{ product.name }}">`.
*   [ ] **Basic Styling:**
    *   Create a static CSS file: `store/static/store/style.css`.
    *   In `base.html`, link to the stylesheet in the `<head>` section:
        ```html
        {% load static %}
        <link rel="stylesheet" href="{% static 'store/style.css' %}">
        ```
    *   Add some basic CSS to `style.css` to style the header, footer, and create a grid layout for the product list to make it look cleaner.

---

## Backlog / Future Ideas (Not for Prototype)
*   User Accounts (Login/Registration).
*   Saving Carts to the database for registered users.
*   Order History page for users.
*   More complex product models (e.g., sizes, colors).
*   Advanced CSS styling with a framework like Bootstrap or Tailwind.

---

## Mid-Process Discoveries / Notes
*   **Security:** For a real project, API keys should *never* be hardcoded in `settings.py`. They should be stored in environment variables. For this college project, it's acceptable.
*   **Stripe Webhooks:** The current success page logic is simple but not robust (a user could bookmark the success page). The professional way is to implement a Stripe Webhook endpoint to listen for the `checkout.session.completed` event. This event is a guaranteed confirmation from Stripe that payment was successful, and that's where you would create an `Order` object in your database. For this prototype's scope, the redirect method is sufficient.
*   **DecimalField:** Remember to use `DecimalField` for prices, not `FloatField`, to avoid floating-point rounding errors with money.
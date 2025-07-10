from django.shortcuts import render, get_object_or_404, redirect
from .models import Product
import stripe
from django.conf import settings
from django.http import JsonResponse
from django.urls import reverse

# Set up Stripe with the secret key
stripe.api_key = settings.STRIPE_SECRET_KEY

# Create your views here.

def product_list_view(request):
    """View that fetches all Product objects from the database"""
    products = Product.objects.all()
    context = {'products': products}
    return render(request, 'store/product_list.html', context)

def product_detail_view(request, product_id):
    """View that fetches a single Product by its ID"""
    product = get_object_or_404(Product, id=product_id)
    context = {'product': product}
    return render(request, 'store/product_detail.html', context)

def add_to_cart(request, product_id):
    """View to add a product to the session-based cart"""
    if request.method == 'POST':
        # Get the product to ensure it exists
        product = get_object_or_404(Product, id=product_id)
        
        # Get cart from session or create an empty one
        cart = request.session.get('cart', {})
        
        # Add product to cart (or increment quantity if already in cart)
        product_id_str = str(product_id)
        if product_id_str in cart:
            cart[product_id_str] += 1
        else:
            cart[product_id_str] = 1
        
        # Save cart back to session
        request.session['cart'] = cart
        
        # Redirect to cart view
        return redirect('store:cart')
    
    # If GET request, redirect to product detail
    return redirect('store:product_detail', product_id=product_id)

def cart_view(request):
    """View to display the contents of the shopping cart"""
    # Get cart from session
    cart = request.session.get('cart', {})
    
    cart_items = []
    total_price = 0
    
    # If cart is not empty, fetch product details
    if cart:
        # Get all product IDs from cart
        product_ids = list(cart.keys())
        products = Product.objects.filter(id__in=product_ids)
        
        # Build cart items with quantities and subtotals
        for product in products:
            product_id_str = str(product.id)
            quantity = cart[product_id_str]
            subtotal = product.price * quantity
            total_price += subtotal
            
            cart_items.append({
                'product': product,
                'quantity': quantity,
                'subtotal': subtotal
            })
    
    context = {
        'cart_items': cart_items,
        'total_price': total_price,
        'cart_empty': len(cart_items) == 0
    }
    
    return render(request, 'store/cart.html', context)

def create_checkout_session(request):
    """Create a Stripe checkout session for the cart items"""
    if request.method == 'POST':
        # Get cart from session
        cart = request.session.get('cart', {})
        
        if not cart:
            # If cart is empty, redirect back to cart
            return redirect('store:cart')
        
        try:
            # Get cart items to create line items for Stripe
            cart_items = []
            product_ids = list(cart.keys())
            products = Product.objects.filter(id__in=product_ids)
            
            line_items = []
            for product in products:
                product_id_str = str(product.id)
                quantity = cart[product_id_str]
                
                line_items.append({
                    'price_data': {
                        'currency': 'usd',
                        'product_data': {
                            'name': product.name,
                            'description': product.description,
                        },
                        'unit_amount': int(product.price * 100),  # Stripe uses cents
                    },
                    'quantity': quantity,
                })
            
            # Create Stripe checkout session
            checkout_session = stripe.checkout.Session.create(
                payment_method_types=['card'],
                line_items=line_items,
                mode='payment',
                success_url=request.build_absolute_uri(reverse('store:payment_success')),
                cancel_url=request.build_absolute_uri(reverse('store:payment_cancelled')),
            )
            
            # Redirect to Stripe checkout
            return redirect(checkout_session.url)
            
        except Exception as e:
            # In a real app, you'd want to log this error
            print(f"Error creating checkout session: {e}")
            return redirect('store:cart')
    
    # If not POST, redirect to cart
    return redirect('store:cart')

def payment_success_view(request):
    """View displayed after successful payment"""
    # Clear the cart from session
    if 'cart' in request.session:
        del request.session['cart']
    
    return render(request, 'store/payment_success.html')

def payment_cancelled_view(request):
    """View displayed when payment is cancelled"""
    return render(request, 'store/payment_cancelled.html')

def update_cart(request):
    """View to update cart quantities (increase/decrease)"""
    if request.method == 'POST':
        product_id = request.POST.get('product_id')
        action = request.POST.get('action')
        
        if product_id and action:
            # Get cart from session
            cart = request.session.get('cart', {})
            product_id_str = str(product_id)
            
            if product_id_str in cart:
                if action == 'increase':
                    cart[product_id_str] += 1
                elif action == 'decrease':
                    if cart[product_id_str] > 1:
                        cart[product_id_str] -= 1
                    else:
                        # Remove item if quantity would be 0
                        del cart[product_id_str]
                
                # Save updated cart back to session
                request.session['cart'] = cart
    
    return redirect('store:cart')

def remove_from_cart(request):
    """View to completely remove an item from the cart"""
    if request.method == 'POST':
        product_id = request.POST.get('product_id')
        
        if product_id:
            # Get cart from session
            cart = request.session.get('cart', {})
            product_id_str = str(product_id)
            
            # Remove item from cart if it exists
            if product_id_str in cart:
                del cart[product_id_str]
                
                # Save updated cart back to session
                request.session['cart'] = cart
    
    return redirect('store:cart')

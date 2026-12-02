import pathlib
import build_site

plan = {
    'business': 'La Casa Rossa', 'tagline': 'Wood-fired pizza and fresh pasta', 'currency': '$',
    'colors': {'primary': '#9b2226', 'accent': '#e9a13b', 'bg': '#fff8f0', 'text': '#2b2118'},
    'pages': [
        {'slug': 'index', 'title': 'Home', 'purpose': 'Welcome'},
        {'slug': 'menu', 'title': 'Menu', 'purpose': 'Our dishes', 'catalog': True},
        {'slug': 'reservations', 'title': 'Reservations', 'purpose': 'Book a table', 'forms': ['reservation']},
        {'slug': 'contact', 'title': 'Contact', 'purpose': 'Find us', 'forms': ['contact'], 'contact': True},
    ]}

data = {
    'forms': [
        {'name': 'reservation', 'title': 'Reserve a table', 'submit_label': 'Reserve',
         'success': 'Thank you! We will confirm your table shortly.',
         'fields': [
             {'name': 'name', 'label': 'Your name', 'type': 'text', 'required': True},
             {'name': 'phone', 'label': 'Phone', 'type': 'tel', 'required': True},
             {'name': 'date', 'label': 'Date', 'type': 'date', 'required': True},
             {'name': 'guests', 'label': 'Guests', 'type': 'number', 'required': True, 'min': 1, 'max': 12},
             {'name': 'notes', 'label': 'Notes', 'type': 'textarea', 'required': False}]},
        {'name': 'contact', 'title': 'Send us a message', 'submit_label': 'Send',
         'fields': [
             {'name': 'name', 'label': 'Name', 'type': 'text', 'required': True},
             {'name': 'email', 'label': 'Email', 'type': 'email', 'required': True},
             {'name': 'message', 'label': 'Message', 'type': 'textarea', 'required': True}]}],
    'catalog': [
        {'category': 'Starters', 'items': [
            {'name': 'Bruschetta', 'description': 'Tomato, basil, garlic', 'price': 7},
            {'name': 'Burrata', 'description': 'With roasted peppers', 'price': 11}]},
        {'category': 'Pizza', 'items': [
            {'name': 'Margherita', 'description': 'Tomato, mozzarella, basil', 'price': 12},
            {'name': 'Diavola', 'description': 'Spicy salami, chili oil', 'price': 14}]},
        {'category': 'Desserts', 'items': [
            {'name': 'Tiramisu', 'description': 'House recipe', 'price': 7}]}],
    'contact': {'address': '12 Garden Street', 'phone': '+1 555 0100',
                'email': 'hello@casarossa.example', 'hours': 'Tue-Sun 12:00-22:00'}}

fragments = {
    'index': '''<section class="hero"><div class="container hero-content">
<h1>La Casa Rossa</h1><p>Wood-fired pizza and fresh pasta, made the way grandma did.</p>
<a class="btn" href="/reservations">Book a table</a></div></section>
<section class="section"><div class="container"><h2 class="section-title">Why people love us</h2>
<div class="grid"><div class="card"><h3>Wood-fired oven</h3><p>Every pizza bakes in 90 seconds at 450 degrees.</p></div>
<div class="card"><h3>Fresh pasta</h3><p>Rolled by hand every morning.</p></div>
<div class="card"><h3>Family table</h3><p>Big tables for big groups.</p></div></div></div></section>''',
    'menu': '''<section class="page-title"><div class="container"><h1>Our menu</h1></div></section>
<section class="section"><div class="container"><div data-catalog></div></div></section>''',
    'reservations': '''<section class="page-title"><div class="container"><h1>Reserve a table</h1></div></section>''',
    'contact': '''<section class="page-title"><div class="container"><h1>Find us</h1></div></section>''',
}

site = build_site.normalize(plan, data)
folder = pathlib.Path('workspace') / 'sample-restaurant'
(folder / 'site.db').unlink(missing_ok=True)
build_site.write_site(folder, site, fragments, theme_css='.hero{padding:110px 0}')
print('Built:', folder)
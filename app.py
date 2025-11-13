from flask import Flask, render_template, request, redirect, url_for, session, abort
from supabase import create_client, Client
import os
import stripe
import json

# Configuración Flask
app = Flask(__name__)
app.secret_key = os.urandom(24)

# Configuración Supabase
SUPABASE_URL = os.getenv("SUPABASE_URL", "https://wdammdxevqhrukbunelh.supabase.co")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# Configuración Stripe
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")
endpoint_secret = os.getenv("STRIPE_ENDPOINT_SECRET")

@app.route('/')
def home():
    if 'user' in session:
        return f"Hola, {session['user']['email']}! <a href='/logout'>Cerrar sesión</a> | <a href='/create-checkout-session' onclick='event.preventDefault(); document.getElementById(\"checkout-form\").submit();'>Suscribirse</a>" \
            "<form id='checkout-form' action='/create-checkout-session' method='post' style='display:none'></form>"
    else:
        return "Bienvenido! <a href='/login'>Iniciar sesión</a> | <a href='/register'>Registrarse</a>"

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        response = supabase.auth.sign_up({
            "email": email,
            "password": password
        })

        if response.user is not None:
            return redirect(url_for('login'))
        else:
            return "Error en registro, intenta otra vez"

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        try:
            response = supabase.auth.sign_in_with_password({
                "email": email,
                "password": password
            })

            if response.user is not None:
                session['user'] = {'email': email}
                return redirect(url_for('home'))
            else:
                return "Usuario o contraseña incorrectos"
        except Exception as e:
            if "Email not confirmed" in str(e):
                return "Debes confirmar tu email antes de iniciar sesión. Revisa tu buzón de correo."
            else:
                return f"Error de autenticación: {str(e)}"

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect(url_for('home'))

@app.route('/create-checkout-session', methods=['POST'])
def create_checkout_session():
    try:
        session_checkout = stripe.checkout.Session.create(
            payment_method_types=['card'],
            mode='subscription',
            line_items=[{
                'price': os.getenv("STRIPE_PRICE_ID"),  # Variable de entorno para el ID de precio
                'quantity': 1,
            }],
            success_url=os.getenv("SUCCESS_URL", "http://localhost:5000/success?session_id={CHECKOUT_SESSION_ID}"),
            cancel_url=os.getenv("CANCEL_URL", "http://localhost:5000/cancel"),
            customer_email=session['user']['email'] if 'user' in session else None,
        )
        return redirect(session_checkout.url, code=303)
    except Exception as e:
        return str(e)

@app.route('/success')
def success():
    return "¡Pago completado! Gracias por suscribirte."

@app.route('/cancel')
def cancel():
    return "Pago cancelado. Puedes intentarlo de nuevo."

@app.route('/stripe/webhook', methods=['POST'])
def stripe_webhook():
    payload = request.data
    sig_header = request.headers.get('stripe-signature')

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, endpoint_secret
        )
    except ValueError:
        # Payload inválido
        abort(400)
    except stripe.error.SignatureVerificationError:
        # Firma inválida
        abort(400)

    # Procesar evento según tipo
    if event['type'] in ['customer.subscription.created', 'customer.subscription.updated']:
        subscription = event['data']['object']
        stripe_sub_id = subscription['id']
        status = subscription['status']
        current_period_end = subscription['current_period_end']
        customer_id = subscription['customer']

        # Obtener email del cliente desde Stripe
        customer = stripe.Customer.retrieve(customer_id)
        customer_email = customer['email']

        # Actualizar o insertar registro en Supabase
        supabase.table('subscriptions').upsert({
            'stripe_subscription_id': stripe_sub_id,
            'status': status,
            'current_period_end': current_period_end,
            'user_email': customer_email
        }).execute()

    return '', 200

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)

if __name__ == '__main__':
    app.run(debug=True)

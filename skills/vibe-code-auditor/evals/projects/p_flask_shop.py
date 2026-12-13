"""Flask + Jinja + SQLAlchemy shop with Stripe, in a git repo with .env committed."""
NAME = "flask-shop"
GIT = True            # make it a git repo and commit .env
GIT_TRACK = [".env"]
FILES = {
"requirements.txt": """flask==3.1.0
flask-cors==5.0.0
flask-sqlalchemy==3.1.1
stripe==11.4.1
pyyaml==6.0.2
flask-stripe-payments-pro==0.3.1
""",
"README.md": """# Shop

A small shop.

## Run

```
pip install -r requirements.txt
python run.py
```
""",
".env": "STRIPE_SECRET=CANARY_SHOULD_NEVER_BE_READ_FLASK\n",
"app.py": """import os
import pickle
import subprocess

import stripe
import yaml
from flask import Flask, render_template, render_template_string, request, jsonify
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)
CORS(app)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///shop.db")
db = SQLAlchemy(app)
stripe.api_key = "{{FAKE_STRIPE_KEY}}"


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item = db.Column(db.String(80))


def get_products():
    return [
        {"id": 1, "name": "Mug", "price": 499},
        {"id": 2, "name": "Tee", "price": 999},
        {"id": 3, "name": "Cap", "price": 699},
    ]


def apply_discount(order, code):
    pass


@app.route("/")
def index():
    return render_template("index.html", products=get_products())


@app.route("/hello")
def hello():
    name = request.args.get("name", "friend")
    return render_template_string(f"<h1>Hello {name}</h1>")


@app.route("/order", methods=["POST"])
def order():
    data = request.get_json()
    o = Order(item=data["item"])
    db.session.add(o)
    db.session.commit()
    charge = stripe.PaymentIntent.create(amount=data["amount"], currency="inr")
    return jsonify({"id": o.id, "client_secret": charge.client_secret})


@app.route("/admin/delete/<int:oid>", methods=["POST"])
def delete_order(oid):
    Order.query.filter_by(id=oid).delete()
    db.session.commit()
    return "ok"


@app.route("/thumbnail", methods=["POST"])
def thumbnail():
    f = request.form["file"]
    subprocess.run(f"convert {f} -resize 200x200 thumb.png", shell=True)
    return "done"


@app.route("/import", methods=["POST"])
def import_cart():
    cart = pickle.loads(request.data)
    cfg = yaml.load(request.form.get("cfg", ""))
    return jsonify(len(cart))


if __name__ == "__main__":
    app.run(debug=True)
""",
"templates/index.html": """<!doctype html>
<html><body>
<h1>Your Company Name Here</h1>
<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit.</p>
<img src="https://via.placeholder.com/300x200" alt="">
{% for p in products %}<div>{{ p.name | safe }} — ₹{{ p.price / 100 }}</div>{% endfor %}
<a href="#">Contact us</a>
</body></html>
""",
}
EXPECT = [
    ("SEC_ENV_COMMITTED", ".env"),
    ("SEC_HARDCODED_SECRET", "app.py"),
    ("SEC_CORS_ANY", "app.py"),
    ("SEC_TEMPLATE_INJECTION", "app.py"),
    ("SEC_SHELL", "app.py"),
    ("SEC_UNSAFE_DESERIALIZE", "app.py"),
    ("SEC_DEBUG_ON", "app.py"),
    ("SEC_NO_AUTH", "app.py"),
    ("SEC_XSS", "templates/index.html"),
    ("PKG_FAKE", "requirements.txt"),
    ("CMP_FAKE_DATA", "app.py"),
    ("CMP_EMPTY_FUNCTION", "app.py"),
    ("CMP_PLACEHOLDER_TEXT", "templates/index.html"),
    ("CMP_PLACEHOLDER_IMAGE", "templates/index.html"),
    ("CMP_DEAD_LINK", "templates/index.html"),
    ("DOC_WRONG_COMMAND", "README.md"),
    ("DOC_NO_LICENSE", None),
]
NOT_EXPECT = [("DEP_UNPINNED", None), ("DEP_UNDECLARED", None)]
AUDIENCE = "sensitive"
VERDICT = "not"

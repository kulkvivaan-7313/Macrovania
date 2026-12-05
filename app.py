import os
import re
import xml.etree.ElementTree as ET
from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from dotenv import load_dotenv
from authlib.integrations.flask_client import OAuth
from stocks import STOCKS 
from main import get_stock_data, API_KEY
from paper_trading import (
    TradeError,
    execute_trade,
    get_account,
    get_previous_trade,
    record_portfolio_snapshot,
    resolve_provider_identity,
)
import time

stock_cache = {
    "prices": {},
    "last_updated": 0
}

CACHE_DURATION = 60

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is missing from .env")

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["DATABASE"] = os.getenv(
    "MACROVANIA_DATABASE",
    os.path.join(app.instance_path, "macrovania.sqlite3"),
)
app.config["PAPER_STARTING_BALANCE"] = os.getenv("PAPER_STARTING_BALANCE", "10000.00")


oauth = OAuth(app)

oauth.register(
    name="google",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={
        "scope": "openid email profile"
    }


)

oauth.register(
    name="github",
    client_id=os.getenv("GITHUB_CLIENT_ID"),
    client_secret=os.getenv("GITHUB_CLIENT_SECRET"),
    access_token_url="https://github.com/login/oauth/access_token",
    authorize_url="https://github.com/login/oauth/authorize",
    api_base_url="https://api.github.com/",
    client_kwargs={
        "scope": "read:user user:email"
    }
)


def _redirect_localhost_oauth_request():
    host, separator, port = request.host.partition(":")
    if request.scheme == "http" and host.lower() == "localhost":
        canonical_host = "127.0.0.1" + (separator + port if separator else "")
        canonical_url = request.url.replace(request.host, canonical_host, 1)
        return redirect(canonical_url)
    return None


def _finish_provider_authentication(
    provider,
    provider_user_id,
    mode,
    legacy_user_id,
    email,
    name,
):
    try:
        user_id = resolve_provider_identity(
            app.config["DATABASE"],
            provider,
            provider_user_id,
            mode,
            legacy_user_id,
            app.config["PAPER_STARTING_BALANCE"],
        )
    except TradeError as error:
        if error.status_code >= 500:
            app.logger.exception("Provider identity resolution failed")
        return str(error), error.status_code

    session.clear()
    session["authenticated_user"] = {
        "id": user_id,
        "provider": provider,
        "email": email,
        "name": name,
    }
    return redirect(url_for("macrovania"))


#This will route the user to the Google authentication page when they access the /auth/google URL. It checks for a valid authentication mode (signup or login) and stores it in the session before redirecting the user to Google's authentication page.
@app.route("/auth/google")
def google_login():
    mode = request.args.get("mode")

    if mode not in ["signup", "login"]:
        return "Invalid authentication mode", 400

    canonical_redirect = _redirect_localhost_oauth_request()
    if canonical_redirect:
        return canonical_redirect

    session["auth_mode"] = mode

    redirect_uri = url_for("google_callback", _external=True)

    return oauth.google.authorize_redirect(redirect_uri)

#This will route the user to the Google authentication callback URL after they have authenticated with Google. It retrieves the access token and user information, checks for required account information, and stores the user information in the session.
@app.route("/auth/google/callback")
def google_callback():
    token = oauth.google.authorize_access_token()

    userinfo = token.get("userinfo")

    if not userinfo:
        return "Google authentication failed", 400

    if not userinfo.get("sub") or not userinfo.get("email"):
        return "Google did not return the required account information", 400

    if userinfo.get("email_verified") is not True:
        return "Google email is not verified", 403

    mode = session.pop("auth_mode", None)

    if mode not in ["signup", "login"]:
        return "Invalid authentication session", 400

    return _finish_provider_authentication(
        provider="google",
        provider_user_id=userinfo["sub"],
        mode=mode,
        legacy_user_id=userinfo["sub"],
        email=userinfo["email"],
        name=userinfo.get("name"),
    )


@app.route("/auth/github")
def github_login():
    mode = request.args.get("mode")
    if mode not in ["signup", "login"]:
        return "Invalid authentication mode", 400

    canonical_redirect = _redirect_localhost_oauth_request()
    if canonical_redirect:
        return canonical_redirect

    session["auth_mode"] = mode
    redirect_uri = url_for("github_callback", _external=True)
    return oauth.github.authorize_redirect(redirect_uri)


@app.route("/auth/github/callback")
def github_callback():
    oauth.github.authorize_access_token()
    response = oauth.github.get("user")
    if response.status_code != 200:
        return "GitHub authentication failed", 502

    userinfo = response.json()
    github_user_id = userinfo.get("id") if isinstance(userinfo, dict) else None
    if type(github_user_id) is not int or github_user_id <= 0:
        return "GitHub did not return a valid account ID", 400

    mode = session.pop("auth_mode", None)
    if mode not in ["signup", "login"]:
        return "Invalid authentication session", 400

    github_id = str(github_user_id)
    return _finish_provider_authentication(
        provider="github",
        provider_user_id=github_id,
        mode=mode,
        legacy_user_id=f"github:{github_id}",
        email=userinfo.get("email"),
        name=userinfo.get("name") or userinfo.get("login"),
    )


#This will route the user to the signup page when they access the /signup URL. It renders the signup.html template.
@app.route("/signup")
def signup():
    return render_template("signup.html")

#This route will route the user to the login page when they access the /login URL. It renders the login.html template.
@app.route("/login")
def login():
    return render_template("login.html")


#This route is the home page of the application. It returns a welcome message when accessed.
@app.route("/")
def home():
    return render_template("index.html")


@app.route("/sitemap.xml")
def sitemap():
    namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
    ET.register_namespace("", namespace)
    urlset = ET.Element(f"{{{namespace}}}urlset")
    url = ET.SubElement(urlset, f"{{{namespace}}}url")
    ET.SubElement(url, f"{{{namespace}}}loc").text = "https://macrovania.onrender.com/"
    return Response(
        ET.tostring(urlset, encoding="utf-8", xml_declaration=True),
        mimetype="application/xml",
    )


@app.route("/google6a736f994fb30e1b.html")
def google_site_verification():
    return send_from_directory(app.root_path, "google6a736f994fb30e1b.html")


@app.route("/macrovania")
def macrovania():
    if not _authenticated_user_id():
        return redirect(url_for("login"))
    return redirect(url_for("overview"))


def _render_authenticated_page(template, active_page):
    if not _authenticated_user_id():
        return redirect(url_for("login"))
    return render_template(
        template,
        active_page=active_page,
        stock_count=len(STOCKS),
    )


@app.route("/overview")
def overview():
    return _render_authenticated_page("overview.html", "overview")


@app.route("/markets")
def markets():
    return _render_authenticated_page("markets.html", "markets")


@app.route("/portfolio")
def portfolio():
    return _render_authenticated_page("portfolio.html", "portfolio")


@app.route("/signout", methods=["POST"])
def signout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/api/stocks")
def stock_catalog():
    return jsonify(STOCKS)

@app.route("/api/stock-prices")
def stock_prices():
    current_time = time.time()

    # Check whether cached prices are still fresh
    if current_time - stock_cache["last_updated"] < CACHE_DURATION:
        return jsonify(stock_cache["prices"])

    prices = {}

    for ticker in STOCKS:
        stock_data = get_stock_data(ticker, API_KEY)

        if stock_data is None:
            continue

        current_price, quote = stock_data
        previous_close = quote.get("previous_close")
        change = None
        change_percent = None

        if previous_close is not None:
            change = current_price - previous_close
            if previous_close != 0:
                change_percent = (change / previous_close) * 100

        prices[ticker] = {
            "price": current_price,
            "previous_close": previous_close,
            "change": change,
            "change_percent": change_percent,
            "latest_trading_day": quote.get("07. latest trading day")
        }

    # Save the newly retrieved prices
    stock_cache["prices"] = prices
    stock_cache["last_updated"] = time.time()

    return jsonify(prices)


def _authenticated_user_id():
    user = session.get("authenticated_user")
    if isinstance(user, dict) and isinstance(user.get("id"), str):
        return user["id"] or None

    user = session.get("google_user")
    if isinstance(user, dict) and isinstance(user.get("sub"), str):
        return user["sub"] or None
    return None


@app.route("/api/account")
def account():
    user_id = _authenticated_user_id()
    if not user_id:
        return jsonify(error="Please log in to view your account.", code="authentication_required"), 401

    try:
        user_account = get_account(
            app.config["DATABASE"],
            user_id,
            app.config["PAPER_STARTING_BALANCE"],
        )
    except TradeError as error:
        return jsonify(error=str(error), code=error.error_code), error.status_code
    return jsonify(account=user_account)


def _latest_available_price(ticker):
    if time.time() - stock_cache["last_updated"] < CACHE_DURATION:
        cached_price = stock_cache["prices"].get(ticker, {}).get("price")
        if cached_price is not None:
            return cached_price

    stock_data = get_stock_data(ticker, API_KEY)
    if stock_data is None:
        return None
    return stock_data[0]


@app.route("/api/portfolio-history")
def portfolio_history():
    user_id = _authenticated_user_id()
    if not user_id:
        return jsonify(error="Please log in to view your portfolio.", code="authentication_required"), 401

    try:
        user_account = get_account(
            app.config["DATABASE"],
            user_id,
            app.config["PAPER_STARTING_BALANCE"],
        )
        current_prices = {}
        for ticker in user_account["holdings"]:
            price = _latest_available_price(ticker)
            if price is None:
                return jsonify(
                    error=f"Unable to get the latest price for {ticker}; no snapshot was recorded.",
                    code="price_unavailable",
                ), 503
            current_prices[ticker] = price

        snapshots = record_portfolio_snapshot(
            app.config["DATABASE"],
            user_id,
            current_prices,
        )
    except TradeError as error:
        return jsonify(error=str(error), code=error.error_code), error.status_code

    return jsonify(
        starting_balance=user_account["starting_balance"],
        snapshots=snapshots,
    )


@app.route("/api/trades", methods=["POST"])
def trade():
    user_id = _authenticated_user_id()
    if not user_id:
        return jsonify(error="Please log in to trade.", code="authentication_required"), 401

    if not request.is_json:
        return jsonify(error="A JSON request body is required.", code="invalid_request"), 415
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="A JSON object is required.", code="invalid_request"), 400

    ticker = payload.get("ticker")
    if not isinstance(ticker, str):
        return jsonify(error="A valid stock ticker is required.", code="invalid_ticker"), 400
    ticker = ticker.strip().upper()
    if ticker not in STOCKS:
        return jsonify(error="That stock is not available for paper trading.", code="invalid_ticker"), 400

    side = payload.get("side")
    if side not in ("buy", "sell"):
        return jsonify(error="Side must be 'buy' or 'sell'.", code="invalid_side"), 400

    quantity = payload.get("quantity")
    if type(quantity) is not int or quantity <= 0:
        return jsonify(error="Quantity must be a positive whole number of shares.", code="invalid_quantity"), 400

    request_id = request.headers.get("Idempotency-Key", "")
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", request_id):
        return jsonify(error="A valid Idempotency-Key header is required.", code="invalid_request_id"), 400

    try:
        previous = get_previous_trade(
            app.config["DATABASE"],
            user_id,
            request_id,
            ticker,
            side,
            quantity,
        )
    except TradeError as error:
        return jsonify(error=str(error), code=error.error_code), error.status_code
    if previous is not None:
        return jsonify(previous)

    stock_data = get_stock_data(ticker, API_KEY)
    if stock_data is None:
        return jsonify(error="Latest market price is unavailable; please try again.", code="price_unavailable"), 503

    current_price, _ = stock_data
    try:
        result = execute_trade(
            app.config["DATABASE"],
            user_id,
            app.config["PAPER_STARTING_BALANCE"],
            request_id,
            ticker,
            side,
            quantity,
            current_price,
        )
    except TradeError as error:
        return jsonify(error=str(error), code=error.error_code), error.status_code

    return jsonify(result)


@app.after_request
def prevent_private_api_caching(response):
    if request.endpoint in {"account", "portfolio_history", "trade"}:
        response.headers["Cache-Control"] = "no-store"
    return response


if __name__ == "__main__":
    app.run(debug=True)
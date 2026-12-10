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
from main import get_stock_data, get_stock_history, API_KEY
from paper_trading import (
    TradeError,
    execute_trade,
    get_account,
    get_trade_history,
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


@app.route("/api/portfolio")
def portfolio_data():
    user_id = _authenticated_user_id()
    if not user_id:
        return jsonify(error="Please log in to view your portfolio.", code="authentication_required"), 401

    try:
        user_account = get_account(
            app.config["DATABASE"],
            user_id,
            app.config["PAPER_STARTING_BALANCE"],
        )
        positions = []
        prices = {}
        previous_close_value = 0
        daily_change = 0
        daily_data_available = True
        daily_trading_day = None
        holdings_value = 0
        for ticker, holding in user_account["holdings"].items():
            if ticker not in STOCKS:
                return jsonify(
                    error=f"Market details are unavailable for holding {ticker}.",
                    code="ticker_unavailable",
                ), 503
            stock_data = get_stock_data(ticker, API_KEY)
            if stock_data is None:
                return jsonify(
                    error=f"Unable to get the latest price for {ticker}. Portfolio values are unavailable.",
                    code="price_unavailable",
                ), 503

            current_price, quote = stock_data
            previous_close = quote.get("previous_close")
            shares = holding["shares"]
            market_value = round(current_price * shares, 2)
            position_cost = holding["total_cost"]
            unrealized_profit_loss = round(market_value - position_cost, 2)
            day_change = None
            day_change_percent = None
            trading_day = quote.get("07. latest trading day")
            if not trading_day:
                daily_data_available = False
            elif daily_trading_day is None:
                daily_trading_day = trading_day
            elif daily_trading_day != trading_day:
                daily_data_available = False

            if previous_close is None or previous_close <= 0:
                daily_data_available = False
            else:
                previous_position_value = previous_close * shares
                day_change = round((current_price - previous_close) * shares, 2)
                day_change_percent = (current_price - previous_close) / previous_close * 100
                previous_close_value += previous_position_value
                daily_change += day_change

            stock = STOCKS[ticker]
            positions.append({
                "ticker": ticker,
                "name": stock["name"],
                "category": stock["category"],
                "sector": stock["sector"],
                "exchange": stock["exchange"],
                "shares": shares,
                "current_price": current_price,
                "market_value": market_value,
                "daily_change": day_change,
                "daily_change_percent": day_change_percent,
                "cost_basis": position_cost,
                "average_cost": position_cost / shares,
                "unrealized_profit_loss": unrealized_profit_loss,
                "unrealized_return_percent": (
                    unrealized_profit_loss / position_cost * 100
                    if position_cost
                    else None
                ),
                "latest_trading_day": trading_day,
                "latest_trading_timestamp": quote.get("latest trading timestamp"),
            })
            prices[ticker] = current_price
            holdings_value += market_value

        if not positions:
            daily_data_available = False
        snapshots = record_portfolio_snapshot(
            app.config["DATABASE"],
            user_id,
            prices,
        )
        total_value = round(user_account["balance"] + holdings_value, 2)
        total_profit_loss = round(total_value - user_account["starting_balance"], 2)
        daily_change = round(daily_change, 2) if daily_data_available else None
        return jsonify(
            account=user_account,
            positions=positions,
            summary={
                "portfolio_value": total_value,
                "cash_balance": user_account["balance"],
                "holdings_value": round(holdings_value, 2),
                "unrealized_profit_loss": round(
                    sum(position["unrealized_profit_loss"] for position in positions),
                    2,
                ),
                "overall_profit_loss": total_profit_loss,
                "overall_return_percent": (
                    total_profit_loss / user_account["starting_balance"] * 100
                    if user_account["starting_balance"]
                    else None
                ),
                "daily_change": daily_change,
                "daily_change_percent": (
                    daily_change / previous_close_value * 100
                    if daily_change is not None and previous_close_value
                    else None
                ),
            },
            transactions=get_trade_history(app.config["DATABASE"], user_id),
            starting_balance=user_account["starting_balance"],
            snapshots=snapshots,
        )
    except TradeError as error:
        return jsonify(error=str(error), code=error.error_code), error.status_code


def _latest_available_price(ticker):
    if time.time() - stock_cache["last_updated"] < CACHE_DURATION:
        cached_price = stock_cache["prices"].get(ticker, {}).get("price")
        if cached_price is not None:
            return cached_price

    stock_data = get_stock_data(ticker, API_KEY)
    if stock_data is None:
        return None
    return stock_data[0]


@app.route("/api/stocks/<ticker>/history")
def stock_history(ticker):
    user_id = _authenticated_user_id()
    if not user_id:
        return jsonify(error="Please log in to view stock history.", code="authentication_required"), 401

    ticker = ticker.strip().upper()
    if ticker not in STOCKS:
        return jsonify(error="That stock is not available for paper trading.", code="invalid_ticker"), 400

    try:
        user_account = get_account(
            app.config["DATABASE"],
            user_id,
            app.config["PAPER_STARTING_BALANCE"],
        )
    except TradeError as error:
        return jsonify(error=str(error), code=error.error_code), error.status_code
    if ticker not in user_account["holdings"]:
        return jsonify(error="You do not currently hold this stock.", code="holding_not_found"), 404

    history = get_stock_history(ticker, API_KEY)
    if history is None:
        return jsonify(error="Stock price history is unavailable; please try again.", code="price_unavailable"), 503
    return jsonify(ticker=ticker, history=history)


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
    if request.endpoint in {"account", "portfolio_data", "stock_history", "portfolio_history", "trade"}:
        response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/robots.txt")
def robots_txt():
    return app.response_class(
        response=(
            "User-agent: *\n"
            "Allow: /\n\n"
            "Sitemap: https://macrovania.onrender.com/sitemap.xml\n"
        ),
        mimetype="text/plain"
    )


if __name__ == "__main__":
    app.run(debug=True)
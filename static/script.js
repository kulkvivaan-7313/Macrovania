
const stockList = document.getElementById("stock-list");
const stockSearch = document.getElementById("stock-search");
const tradeMessage = document.getElementById("trade-message");
const portfolioHoldings = document.getElementById("portfolio-holdings");
const portfolioSummary = document.getElementById("portfolio-summary");
const portfolioEmpty = document.getElementById("portfolio-empty");
const virtualBalance = document.getElementById("virtual-balance");

async function fetchJson(url, options) {
    const response = await fetch(url, options);
    let data;
    try {
        data = await response.json();
    } catch (error) {
        throw new Error("The server returned an invalid response.");
    }
    if (!response.ok) {
        throw new Error(data.error || "The request could not be completed.");
    }
    return data;
}

function renderAccount(account) {
    virtualBalance.textContent = `$${account.balance.toFixed(2)}`;

    const holdings = Object.entries(account.holdings);
    portfolioSummary.textContent = holdings.length
        ? `Starting virtual balance: $${account.starting_balance.toFixed(2)}`
        : "Your account is ready for paper trading.";
    portfolioEmpty.hidden = holdings.length > 0;
    portfolioHoldings.innerHTML = holdings.map(([ticker, holding]) => `
        <div class="portfolio-row">
            <strong>${ticker}</strong>
            <span>${holding.shares} shares</span>
            <span>Cost basis: $${holding.total_cost.toFixed(2)}</span>
            <span>Average cost: $${(holding.total_cost / holding.shares).toFixed(2)}</span>
        </div>
    `).join("");
}

async function loadAccount() {
    try {
        const result = await fetchJson("/api/account");
        renderAccount(result.account);
    } catch (error) {
        portfolioSummary.textContent = error.message;
    }
}

function renderStockCard(ticker, stock, stockPrice) {
    const change = stockPrice && Number.isFinite(stockPrice.change)
        ? stockPrice.change
        : null;
    const changePercent = stockPrice && Number.isFinite(stockPrice.change_percent)
        ? stockPrice.change_percent
        : null;
    const changeClass = change === null
        ? "stock-change-unavailable"
        : change > 0
            ? "stock-change-positive"
            : change < 0
                ? "stock-change-negative"
                : "stock-change-neutral";
    const changeLabel = change === null
        ? "Unavailable"
        : `${change > 0 ? "+" : change < 0 ? "-" : ""}$${Math.abs(change).toFixed(2)}`;
    const changePercentLabel = changePercent === null
        ? "Percentage unavailable"
        : `${changePercent > 0 ? "+" : ""}${changePercent.toFixed(2)}%`;
    const priceLabel = stockPrice && Number.isFinite(stockPrice.price)
        ? `$${stockPrice.price.toFixed(2)}`
        : "Unavailable";

    const stockCard = document.createElement("div");
    stockCard.className = "stock-card";
    stockCard.dataset.search = `${stock.name} ${ticker}`.toLowerCase();
    const displayedPrice = stockPrice && Number.isFinite(stockPrice.price)
        ? stockPrice.price.toFixed(2)
        : "";
    stockCard.innerHTML = `
        <h3>${stock.name}</h3>
        <p class="stock-ticker">${ticker}</p>
        <p class="stock-price-label">LATEST AVAILABLE PRICE</p>
        <p class="stock-price">${priceLabel}</p>
        <p class="stock-daily-change ${changeClass}">
            ${changeLabel} (${changePercentLabel})
        </p>
        <p class="stock-category">${stock.category}</p>
        <p class="stock-exchange">${stock.exchange}</p>
        <p class="stock-exchange">
            Trading Day: ${stockPrice && stockPrice.latest_trading_day ? stockPrice.latest_trading_day : "Unavailable"}
        </p>
        <form class="trade-form" data-ticker="${ticker}" data-price="${displayedPrice}">
            <label>
                Shares
                <input type="number" name="quantity" min="1" step="1" required>
            </label>
            <div class="trade-buttons">
                <button type="submit" name="side" value="buy">Buy</button>
                <button type="submit" name="side" value="sell" class="sell-button">Sell</button>
            </div>
        </form>
    `;
    return stockCard;
}

async function loadStocks() {
    try {
        const [stocks, prices] = await Promise.all([
            fetchJson("/api/stocks"),
            fetchJson("/api/stock-prices")
        ]);
        stockList.innerHTML = "";
        for (const ticker in stocks) {
            stockList.appendChild(renderStockCard(ticker, stocks[ticker], prices[ticker]));
        }
    } catch (error) {
        stockList.innerHTML = `<p class="loading-message">${error.message}</p>`;
    }
}

function makeRequestId() {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}

stockList.addEventListener("submit", async function (event) {
    const form = event.target.closest(".trade-form");
    if (!form) {
        return;
    }
    event.preventDefault();

    const quantity = Number(form.elements.quantity.value);
    const side = event.submitter.value;
    if (!Number.isSafeInteger(quantity) || quantity <= 0) {
        tradeMessage.textContent = "Enter a positive whole number of shares.";
        return;
    }

    const displayedPrice = Number(form.dataset.price);
    const estimatedTotal = quantity * displayedPrice;
    if (!form.dataset.price || !Number.isFinite(displayedPrice) || !Number.isFinite(estimatedTotal)) {
        tradeMessage.textContent = "The displayed share price is unavailable; the trade total cannot be estimated.";
        return;
    }

    const formattedTotal = new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    }).format(estimatedTotal);
    const ticker = form.dataset.ticker;
    const confirmationMessage = side === "buy"
        ? `Do you want to buy ${quantity} shares of ${ticker} for an estimated total of ${formattedTotal}?`
        : `Do you want to sell ${quantity} shares of ${ticker} for an estimated total of ${formattedTotal}?`;
    if (!window.confirm(confirmationMessage)) {
        return;
    }

    const buttons = form.querySelectorAll("button");
    buttons.forEach(button => button.disabled = true);
    tradeMessage.textContent = "Submitting paper trade...";
    const submission = JSON.stringify({ ticker: form.dataset.ticker, side, quantity });
    try {
        if (form.dataset.pendingSubmission !== submission) {
            form.dataset.pendingSubmission = submission;
            form.dataset.idempotencyKey = makeRequestId();
        }
        const result = await fetchJson("/api/trades", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Idempotency-Key": form.dataset.idempotencyKey
            },
            body: submission
        });
        delete form.dataset.pendingSubmission;
        delete form.dataset.idempotencyKey;
        renderAccount(result.account);
        const resultText = side === "sell"
            ? ` Realized ${result.realized_profit_loss >= 0 ? "gain" : "loss"}: $${Math.abs(result.realized_profit_loss).toFixed(2)}.`
            : "";
        tradeMessage.textContent =
            `${side === "buy" ? "Bought" : "Sold"} ${quantity} ${form.dataset.ticker} share(s) at $${result.price.toFixed(2)}. Total: $${result.total.toFixed(2)}.${resultText}`;
        form.elements.quantity.value = "";
    } catch (error) {
        tradeMessage.textContent = error.message;
    } finally {
        buttons.forEach(button => button.disabled = false);
    }
});

stockSearch.addEventListener("input", function () {
    const searchTerm = stockSearch.value.toLowerCase();
    document.querySelectorAll(".stock-card").forEach(function (card) {
        card.style.display = card.dataset.search.includes(searchTerm) ? "block" : "none";
    });
});

loadAccount();
loadStocks();

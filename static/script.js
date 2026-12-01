
const stockList = document.getElementById("stock-list");
const stockSearch = document.getElementById("stock-search");
const categoryFilter = document.getElementById("category-filter");
const tradeMessage = document.getElementById("trade-message");
const portfolioHoldings = document.getElementById("portfolio-holdings");
const portfolioSummary = document.getElementById("portfolio-summary");
const portfolioEmpty = document.getElementById("portfolio-empty");
const portfolioChart = document.getElementById("portfolio-chart");
const portfolioHistorySummary = document.getElementById("portfolio-history-summary");
const virtualBalance = document.getElementById("virtual-balance");
// Fetches JSON data from the specified URL with the given options, handling errors and returning the parsed JSON.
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
// Renders the account information, including virtual balance and portfolio holdings.
function renderAccount(account) {
    if (virtualBalance) {
        virtualBalance.textContent = `$${account.balance.toFixed(2)}`;
    }

    if (portfolioSummary && portfolioHoldings && portfolioEmpty) {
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
}
// Loads the account information from the server and renders it, handling any errors that may occur.
async function loadAccount() {
    if (!virtualBalance && !portfolioSummary) {
        return;
    }

    try {
        const result = await fetchJson("/api/account");
        renderAccount(result.account);
    } catch (error) {
        if (portfolioSummary) {
            portfolioSummary.textContent = error.message;
        }
    }
}

function formatCurrency(value) {
    return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD"
    }).format(value);
}

function renderPortfolioChart(snapshots) {
    const context = portfolioChart.getContext("2d");
    const width = Math.max(portfolioChart.clientWidth, 320);
    const height = 300;
    const pixelRatio = window.devicePixelRatio || 1;
    portfolioChart.width = width * pixelRatio;
    portfolioChart.height = height * pixelRatio;
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, width, height);

    const values = snapshots.flatMap(snapshot => [
        snapshot.portfolio_value,
        snapshot.holdings_value
    ]);
    let minimum = Math.min(...values);
    let maximum = Math.max(...values);
    if (minimum === maximum) {
        const padding = Math.max(maximum * 0.05, 1);
        minimum = Math.max(0, minimum - padding);
        maximum += padding;
    } else {
        const padding = (maximum - minimum) * 0.12;
        minimum = Math.max(0, minimum - padding);
        maximum += padding;
    }

    const left = 74;
    const right = 18;
    const top = 18;
    const bottom = 48;
    const plotWidth = width - left - right;
    const plotHeight = height - top - bottom;
    const xFor = index => snapshots.length === 1
        ? left + plotWidth / 2
        : left + index * plotWidth / (snapshots.length - 1);
    const yFor = value => top + (maximum - value) / (maximum - minimum) * plotHeight;
// Draw grid lines and labels for the y-axis values.
    context.font = "12px Inter, sans-serif";
    context.textAlign = "right";
    context.textBaseline = "middle";
    for (let index = 0; index <= 4; index += 1) {
        const value = minimum + (maximum - minimum) * index / 4;
        const y = yFor(value);
        context.strokeStyle = "#293b56";
        context.beginPath();
        context.moveTo(left, y);
        context.lineTo(width - right, y);
        context.stroke();
        context.fillStyle = "#94a3b8";
        context.fillText(
            `$${value.toLocaleString("en-US", { maximumFractionDigits: 0 })}`,
            left - 8,
            y
        );
    }
// Draw the portfolio value and holdings value series on the chart.
    function drawSeries(key, color) {
        context.strokeStyle = color;
        context.fillStyle = color;
        context.lineWidth = 2.5;
        context.beginPath();
        snapshots.forEach((snapshot, index) => {
            const x = xFor(index);
            const y = yFor(snapshot[key]);
            if (index === 0) {
                context.moveTo(x, y);
            } else {
                context.lineTo(x, y);
            }
        });
        context.stroke();
        snapshots.forEach((snapshot, index) => {
            context.beginPath();
            context.arc(xFor(index), yFor(snapshot[key]), 3.5, 0, Math.PI * 2);
            context.fill();
        });
    }

    drawSeries("portfolio_value", "#38bdf8");
    drawSeries("holdings_value", "#a78bfa");

    context.fillStyle = "#94a3b8";
    context.textAlign = snapshots.length === 1 ? "center" : "left";
    context.textBaseline = "top";
    const firstDate = new Date(snapshots[0].timestamp).toLocaleDateString(
        undefined,
        { month: "short", day: "numeric" }
    );
    context.fillText(firstDate, xFor(0), height - bottom + 12);
    if (snapshots.length > 1) {
        const lastDate = new Date(snapshots[snapshots.length - 1].timestamp).toLocaleDateString(
            undefined,
            { month: "short", day: "numeric" }
        );
        context.textAlign = "right";
        context.fillText(lastDate, xFor(snapshots.length - 1), height - bottom + 12);
    }
}

async function loadPortfolioHistory() {
    if (!portfolioChart || !portfolioHistorySummary) {
        return;
    }

    try {
        const result = await fetchJson("/api/portfolio-history");
        const snapshots = result.snapshots;
        if (!snapshots.length) {
            portfolioHistorySummary.textContent = "There is no portfolio history to show yet.";
            return;
        }

        renderPortfolioChart(snapshots);
        const latest = snapshots[snapshots.length - 1];
        const gainLoss = latest.portfolio_value - result.starting_balance;
        const returnPercent = result.starting_balance
            ? gainLoss / result.starting_balance * 100
            : 0;
        portfolioHistorySummary.textContent =
            `Account value: ${formatCurrency(latest.portfolio_value)}. ` +
            `Holdings value: ${formatCurrency(latest.holdings_value)}. ` +
            `Overall ${gainLoss >= 0 ? "gain" : "loss"}: ${formatCurrency(Math.abs(gainLoss))} ` +
            `(${returnPercent >= 0 ? "+" : ""}${returnPercent.toFixed(2)}%).` +
            (snapshots.length === 1
                ? " One point is saved so far; come back later to see the trend."
                : ` Showing ${snapshots.length} recorded snapshots.`);
    } catch (error) {
        portfolioHistorySummary.textContent = error.message;
    }
}
// Classifies the market move based on the percentage change and returns a label and CSS class for styling.
function classifyMarketMove(changePercent) {
    if (!Number.isFinite(changePercent)) {
        return { label: "Unavailable", className: "stock-signal-unavailable" };
    }

    const roundedChange = Number(changePercent.toFixed(2));

    if (roundedChange >= 5) {
        return { label: "Strong Positive", className: "stock-signal-strong-buy" };
    }
    if (roundedChange >= 1) {
        return { label: "Positive", className: "stock-signal-good-trade" };
    }
    if (roundedChange >= -1) {
        return { label: "Neutral", className: "stock-signal-hold" };
    }
    if (roundedChange >= -5) {
        return { label: "Negative", className: "stock-signal-good-sell" };
    }

    return { label: "Strong Negative", className: "stock-signal-strong-sell" };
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
    const signal = classifyMarketMove(changePercent);
    const priceLabel = stockPrice && Number.isFinite(stockPrice.price)
        ? `$${stockPrice.price.toFixed(2)}`
        : "Unavailable";

    const stockCard = document.createElement("div");
    stockCard.className = "stock-card";
    stockCard.dataset.search = `${stock.name} ${ticker}`.toLowerCase();
    stockCard.dataset.category = stock.category;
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
        <p class="stock-signal ${signal.className}">${signal.label}</p>
        <p class="stock-category">${stock.category} · ${stock.sector}</p>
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
        const categories = [...new Set(
            Object.values(stocks).map(stock => stock.category)
        )].sort();
        categoryFilter.innerHTML = '<option value="">All categories</option>';
        categories.forEach(category => {
            const option = document.createElement("option");
            option.value = category;
            option.textContent = category;
            categoryFilter.appendChild(option);
        });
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

if (stockList) {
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

function filterStocks() {
    const searchTerm = stockSearch.value.toLowerCase();
    const selectedCategory = categoryFilter.value;
    document.querySelectorAll(".stock-card").forEach(function (card) {
        const matchesSearch = card.dataset.search.includes(searchTerm);
        const matchesCategory = !selectedCategory || card.dataset.category === selectedCategory;
        card.style.display = matchesSearch && matchesCategory ? "block" : "none";
    });
}

stockSearch.addEventListener("input", filterStocks);
categoryFilter.addEventListener("change", filterStocks);
}

if (virtualBalance || portfolioSummary) {
    loadAccount();
}
if (stockList) {
    loadStocks();
}
if (portfolioChart) {
    loadPortfolioHistory();
}

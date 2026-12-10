
const stockList = document.getElementById("stock-list");
const stockSearch = document.getElementById("stock-search");
const categoryFilter = document.getElementById("category-filter");
const tradeMessage = document.getElementById("trade-message");
const portfolioHoldings = document.getElementById("portfolio-holdings");
const portfolioSummary = document.getElementById("portfolio-summary");
const portfolioEmpty = document.getElementById("portfolio-empty");
const portfolioChart = document.getElementById("portfolio-chart");
const portfolioHistorySummary = document.getElementById("portfolio-history-summary");
const historyAccountValue = document.getElementById("history-account-value");
const historyHoldingsValue = document.getElementById("history-holdings-value");
const historyOverallLoss = document.getElementById("history-overall-loss");
const downloadPortfolioReport = document.getElementById("download-portfolio-report");
const virtualBalance = document.getElementById("virtual-balance");
const portfolioValue = document.getElementById("portfolio-value");
const portfolioCash = document.getElementById("portfolio-cash");
const portfolioUnrealized = document.getElementById("portfolio-unrealized");
const portfolioReturn = document.getElementById("portfolio-return");
const portfolioDaily = document.getElementById("portfolio-daily");
const portfolioSort = document.getElementById("portfolio-sort");
const portfolioCategory = document.getElementById("portfolio-category");
const holdingDetails = document.getElementById("holding-details");
const holdingDetailsTitle = document.getElementById("holding-details-title");
const holdingDetailsSummary = document.getElementById("holding-details-summary");
const holdingChart = document.getElementById("holding-chart");
const holdingChartSummary = document.getElementById("holding-chart-summary");
const holdingTransactions = document.getElementById("holding-transactions");
let portfolioPositions = [];
let portfolioTransactions = [];
let selectedHolding = null;
let portfolioReport = null;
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

function formatPercent(value) {
    if (!Number.isFinite(value)) {
        return "Unavailable";
    }
    return `${value >= 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function setPortfolioMetric(element, value, tone) {
    if (!element) {
        return;
    }
    element.textContent = value;
    element.classList.toggle("portfolio-positive", tone === "positive");
    element.classList.toggle("portfolio-negative", tone === "negative");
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

    const values = snapshots.map(snapshot => snapshot.portfolio_value);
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
    if (snapshots.length > 1) {
        const area = context.createLinearGradient(0, top, 0, height - bottom);
        area.addColorStop(0, "rgba(56, 189, 248, 0.3)");
        area.addColorStop(1, "rgba(56, 189, 248, 0)");
        context.beginPath();
        snapshots.forEach((snapshot, index) => {
            const x = xFor(index);
            const y = yFor(snapshot.portfolio_value);
            if (index === 0) {
                context.moveTo(x, y);
            } else {
                context.lineTo(x, y);
            }
        });
        context.lineTo(xFor(snapshots.length - 1), height - bottom);
        context.lineTo(xFor(0), height - bottom);
        context.closePath();
        context.fillStyle = area;
        context.fill();
    }

    context.strokeStyle = "#38bdf8";
    context.lineWidth = 2.5;
    context.beginPath();
    snapshots.forEach((snapshot, index) => {
        const x = xFor(index);
        const y = yFor(snapshot.portfolio_value);
        if (index === 0) {
            context.moveTo(x, y);
        } else {
            context.lineTo(x, y);
        }
    });
    context.stroke();
    context.fillStyle = "#38bdf8";
    snapshots.forEach((snapshot, index) => {
        context.beginPath();
        context.arc(xFor(index), yFor(snapshot.portfolio_value), 3.5, 0, Math.PI * 2);
        context.fill();
    });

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

function renderPortfolioHistory(result) {
    if (!portfolioChart || !portfolioHistorySummary) {
        return;
    }

    const snapshots = result.snapshots;
    const overallProfitLoss = result.summary.overall_profit_loss;
    setPortfolioMetric(historyAccountValue, formatCurrency(result.summary.portfolio_value));
    setPortfolioMetric(historyHoldingsValue, formatCurrency(result.summary.holdings_value));
    setPortfolioMetric(
        historyOverallLoss,
        overallProfitLoss === 0
            ? "$0.00 (break-even)"
            : `${formatCurrency(Math.abs(overallProfitLoss))} ${overallProfitLoss < 0 ? "loss" : "gain"}`,
        overallProfitLoss > 0 ? "positive" : overallProfitLoss < 0 ? "negative" : null
    );
    if (!snapshots.length) {
        portfolioHistorySummary.textContent = "There is no portfolio history to show yet.";
        return;
    }

    renderPortfolioChart(snapshots);
    portfolioHistorySummary.textContent =
        (snapshots.length === 1
            ? "One point is saved so far; come back later to see the trend."
            : `Showing ${snapshots.length} recorded snapshots.`);
}

function pdfSafeText(value) {
    return String(value)
        .replace(/[^\x20-\x7E]/g, "?")
        .replace(/\\/g, "\\\\")
        .replace(/\(/g, "\\(")
        .replace(/\)/g, "\\)");
}

function createTextPdf(lines) {
    const linesPerPage = 48;
    const pages = [];
    for (let index = 0; index < lines.length; index += linesPerPage) {
        pages.push(lines.slice(index, index + linesPerPage));
    }

    const objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        `<< /Type /Pages /Kids [${pages.map((_, index) => `${4 + index * 2} 0 R`).join(" ")}] /Count ${pages.length} >>`,
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ];
    pages.forEach(pageLines => {
        const pageObject = objects.length + 1;
        const contentObject = pageObject + 1;
        const commands = [
            "BT",
            "/F1 10 Tf",
            "50 750 Td",
            "14 TL",
            ...pageLines.map(line => `(${pdfSafeText(line)}) Tj T*`),
            "ET",
        ].join("\n");
        objects.push(
            `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents ${contentObject} 0 R >>`,
            `<< /Length ${commands.length} >>\nstream\n${commands}\nendstream`
        );
    });

    let pdf = "%PDF-1.4\n";
    const offsets = [0];
    objects.forEach((object, index) => {
        offsets.push(pdf.length);
        pdf += `${index + 1} 0 obj\n${object}\nendobj\n`;
    });
    const xrefOffset = pdf.length;
    pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
    offsets.slice(1).forEach(offset => {
        pdf += `${String(offset).padStart(10, "0")} 00000 n \n`;
    });
    pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`;
    return new Blob([pdf], { type: "application/pdf" });
}

function downloadPortfolioPdf() {
    if (!portfolioReport) {
        throw new Error("Portfolio data is not available for a report yet.");
    }

    const { positions, snapshots, summary, starting_balance: startingBalance } =
        portfolioReport;
    const reportLines = [
        "Macrovania Portfolio Report",
        `Generated: ${new Date().toLocaleString()}`,
        "",
        "Portfolio summary",
        `Account value: ${formatCurrency(summary.portfolio_value)}`,
        `Holdings value: ${formatCurrency(summary.holdings_value)}`,
        `Available cash: ${formatCurrency(summary.cash_balance)}`,
        `Starting balance: ${formatCurrency(startingBalance)}`,
        `Overall ${summary.overall_profit_loss < 0 ? "loss" : "gain"}: ${formatCurrency(Math.abs(summary.overall_profit_loss))} (${formatPercent(summary.overall_return_percent)})`,
        "",
        "Current holdings",
        ...(positions.length
            ? positions.map(position =>
                `${position.ticker} - ${position.shares} shares - value ${formatCurrency(position.market_value)} - unrealized P/L ${formatCurrency(position.unrealized_profit_loss)}`
            )
            : ["No current holdings."]),
        "",
        `Portfolio value history (${snapshots.length} snapshots)`,
        ...snapshots.map(snapshot =>
            `${new Date(snapshot.timestamp).toLocaleString()} - ${formatCurrency(snapshot.portfolio_value)}`
        ),
    ];
    const blob = createTextPdf(reportLines);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `macrovania-portfolio-${new Date().toISOString().slice(0, 10)}.pdf`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[character]);
}

function renderPortfolioMetrics(summary) {
    setPortfolioMetric(portfolioValue, formatCurrency(summary.portfolio_value));
    setPortfolioMetric(portfolioCash, formatCurrency(summary.cash_balance));
    setPortfolioMetric(
        portfolioUnrealized,
        formatCurrency(summary.unrealized_profit_loss),
        summary.unrealized_profit_loss > 0 ? "positive"
            : summary.unrealized_profit_loss < 0 ? "negative" : null
    );
    setPortfolioMetric(
        portfolioReturn,
        `${formatCurrency(summary.overall_profit_loss)} · ${formatPercent(summary.overall_return_percent)}`,
        summary.overall_profit_loss > 0 ? "positive"
            : summary.overall_profit_loss < 0 ? "negative" : null
    );
    setPortfolioMetric(
        portfolioDaily,
        summary.daily_change === null
            ? "Unavailable"
            : `${formatCurrency(summary.daily_change)} · ${formatPercent(summary.daily_change_percent)}`,
        summary.daily_change > 0 ? "positive"
            : summary.daily_change < 0 ? "negative" : null
    );
}

function renderPortfolioRows() {
    const filter = portfolioCategory.value.split(":");
    const positions = portfolioPositions.filter(position =>
        !portfolioCategory.value || position[filter[0]] === filter[1]
    );
    const sorting = {
        "value-high": (a, b) => b.market_value - a.market_value,
        "value-low": (a, b) => a.market_value - b.market_value,
        gainers: (a, b) => b.unrealized_profit_loss - a.unrealized_profit_loss,
        losers: (a, b) => a.unrealized_profit_loss - b.unrealized_profit_loss,
        alphabetical: (a, b) => a.ticker.localeCompare(b.ticker),
    };
    positions.sort(sorting[portfolioSort.value]);
    document.getElementById("portfolio-holdings").innerHTML = positions.map(position => {
        const tone = value => value > 0 ? "portfolio-positive"
            : value < 0 ? "portfolio-negative" : "";
        return `
            <button type="button" class="portfolio-row" data-ticker="${escapeHtml(position.ticker)}"
                aria-pressed="${position.ticker === selectedHolding}">
                <span class="holding-identity">
                    <span class="holding-icon" aria-hidden="true">${escapeHtml(position.ticker.slice(0, 2))}</span>
                    <span class="holding-name"><strong>${escapeHtml(position.ticker)}</strong>
                    <small>${escapeHtml(position.name)}</small></span>
                </span>
                <span><small class="holding-value-label">Shares</small><strong>${position.shares}</strong></span>
                <span><small class="holding-value-label">Last price</small><strong>${formatCurrency(position.current_price)}</strong></span>
                <span><small class="holding-value-label">Market value</small><strong>${formatCurrency(position.market_value)}</strong></span>
                <span><small class="holding-value-label">Day</small><strong class="${tone(position.daily_change)}">${formatPercent(position.daily_change_percent)}</strong></span>
                <span><small class="holding-value-label">Unrealized P&amp;L</small><strong class="${tone(position.unrealized_profit_loss)}">${formatCurrency(position.unrealized_profit_loss)}</strong></span>
            </button>`;
    }).join("");
    document.getElementById("portfolio-holding-count").textContent =
        `(${portfolioPositions.length})`;
    document.getElementById("portfolio-empty").hidden = portfolioPositions.length > 0;
    document.getElementById("portfolio-filter-empty").hidden =
        positions.length > 0 || portfolioPositions.length === 0;
}

function renderHoldingChart(history) {
    if (!history.length) {
        holdingChartSummary.textContent = "No daily price history is available.";
        return;
    }
    const context = holdingChart.getContext("2d");
    const width = Math.max(holdingChart.clientWidth, 280);
    const height = 240;
    const ratio = window.devicePixelRatio || 1;
    holdingChart.width = width * ratio;
    holdingChart.height = height * ratio;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const prices = history.map(point => point.close);
    let min = Math.min(...prices);
    let max = Math.max(...prices);
    if (min === max) {
        min -= Math.max(min * 0.03, 1);
        max += Math.max(max * 0.03, 1);
    }
    const left = 64;
    const top = 14;
    const bottom = 32;
    const x = index => left + index * (width - left - 12) / Math.max(history.length - 1, 1);
    const y = price => top + (max - price) / (max - min) * (height - top - bottom);
    context.clearRect(0, 0, width, height);
    context.font = "11px Nunito, sans-serif";
    context.textAlign = "right";
    context.textBaseline = "middle";
    for (let index = 0; index <= 3; index += 1) {
        const price = min + (max - min) * index / 3;
        const yPosition = y(price);
        context.strokeStyle = "#293b56";
        context.beginPath();
        context.moveTo(left, yPosition);
        context.lineTo(width - 12, yPosition);
        context.stroke();
        context.fillStyle = "#94a3b8";
        context.fillText(formatCurrency(price), left - 6, yPosition);
    }
    context.strokeStyle = "#38bdf8";
    context.beginPath();
    history.forEach((point, index) => {
        if (index) context.lineTo(x(index), y(point.close));
        else context.moveTo(x(index), y(point.close));
    });
    context.stroke();
    context.fillStyle = "#94a3b8";
    context.textBaseline = "top";
    context.textAlign = "left";
    context.fillText(history[0].timestamp.slice(0, 10), left, height - 12);
    context.textAlign = "right";
    context.fillText(history[history.length - 1].timestamp.slice(0, 10), width - 12, height - 12);
    holdingChartSummary.textContent = `${history.length} daily closing prices from Alpaca IEX.`;
}

async function showHoldingDetails(ticker) {
    selectedHolding = ticker;
    renderPortfolioRows();
    const position = portfolioPositions.find(item => item.ticker === ticker);
    if (!position) return;

    holdingDetails.hidden = false;
    holdingDetailsTitle.textContent = `${ticker} · ${position.name}`;
    holdingDetailsSummary.innerHTML = [
        ["Last price", formatCurrency(position.current_price)],
        ["Shares", position.shares],
        ["Position value", formatCurrency(position.market_value)],
        ["Average cost", formatCurrency(position.average_cost)],
        ["Unrealized P&L", formatCurrency(position.unrealized_profit_loss)],
        ["Trading day", position.latest_trading_day || "Unavailable"],
        ["Last trade", position.latest_trading_timestamp
            ? new Date(position.latest_trading_timestamp).toLocaleString()
            : "Timestamp unavailable"],
    ].map(([label, value]) => `
        <div class="holding-detail-metric"><span class="holding-value-label">${label}</span>
        <strong>${escapeHtml(value)}</strong></div>`).join("");

    const transactions = portfolioTransactions.filter(item => item.ticker === ticker);
    holdingTransactions.innerHTML = transactions.length
        ? transactions.map(item => `
            <div class="holding-transaction">
                <span><strong>${item.side.toUpperCase()} ${item.quantity}</strong>
                <small>${item.quantity} at ${formatCurrency(item.price)} ·
                ${item.timestamp ? new Date(item.timestamp).toLocaleString() : "Date not recorded"}</small>
                ${item.realized_profit_loss === null ? "" : `<small>Realized ${formatCurrency(item.realized_profit_loss)}</small>`}</span>
                <span>${formatCurrency(item.total)}</span>
            </div>`).join("")
        : "No recorded trades for this holding.";

    holdingChartSummary.textContent = "Loading daily prices...";
    try {
        const result = await fetchJson(`/api/stocks/${encodeURIComponent(ticker)}/history`);
        if (selectedHolding === ticker) {
            renderHoldingChart(result.history);
        }
    } catch (error) {
        holdingChartSummary.textContent = error.message;
    }
}

async function loadPortfolio() {
    const error = document.getElementById("portfolio-error");
    try {
        const result = await fetchJson("/api/portfolio");
        portfolioReport = result;
        renderPortfolioMetrics(result.summary);
        portfolioPositions = result.positions;
        portfolioTransactions = result.transactions;
        portfolioCategory.innerHTML = '<option value="">All holdings</option>';
        const filters = new Set();
        portfolioPositions.forEach(position => {
            filters.add(`category:${position.category}`);
            filters.add(`sector:${position.sector}`);
        });
        [...filters].sort().forEach(value => {
            const option = document.createElement("option");
            option.value = value;
            option.textContent = `${value.split(":")[1]} (${value.split(":")[0]})`;
            portfolioCategory.appendChild(option);
        });
        renderPortfolioRows();
        renderPortfolioHistory(result);
        downloadPortfolioReport.disabled = false;
        error.hidden = true;
    } catch (exception) {
        error.textContent = exception.message;
        error.hidden = false;
        [
            portfolioValue,
            portfolioCash,
            portfolioUnrealized,
            portfolioReturn,
            portfolioDaily,
        ].forEach(element => setPortfolioMetric(element, "Unavailable"));
        [
            historyAccountValue,
            historyHoldingsValue,
            historyOverallLoss,
        ].forEach(element => setPortfolioMetric(element, "Unavailable"));
        downloadPortfolioReport.disabled = true;
    }
}

if (portfolioValue) {
    portfolioSort.addEventListener("change", renderPortfolioRows);
    portfolioCategory.addEventListener("change", renderPortfolioRows);
    document.getElementById("portfolio-holdings").addEventListener("click", event => {
        const row = event.target.closest(".portfolio-row");
        if (row) showHoldingDetails(row.dataset.ticker);
    });
    downloadPortfolioReport.addEventListener("click", () => {
        try {
            downloadPortfolioPdf();
        } catch (error) {
            const portfolioError = document.getElementById("portfolio-error");
            portfolioError.textContent = error.message;
            portfolioError.hidden = false;
        }
    });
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
if (portfolioValue) {
    loadPortfolio();
}

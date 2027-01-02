// MoneyFlow widgets for Scriptable (iPhone and iPad).
// Run this once in Scriptable to add your widget key. The key stays in this device's Keychain.
// To choose what a widget shows, edit the widget and type one of these words as its Parameter:
//   overview, transactions, budgets, balances, spending, bills, goals

const API = "https://moneyflow-api-8ati.onrender.com";
const DASHBOARD = "https://samuelsudeepayyala.github.io/money-management/";
const KEY = "moneyflow.widget.key";
const CACHE = "moneyflow.widget.cache";

// One look for light and dark mode: a deep card with light text.
const CARD = ["#26306a", "#141a3a"];
const INK = new Color("#ffffff");
const MUTED = new Color("#aab4dc");
const GREEN = "#5fe0ae";
const RED = "#ff9191";
const BLUE = "#8fa5ff";

// ---------- Data ----------

const isoDate = date => [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"), String(date.getDate()).padStart(2, "0")].join("-");
const localDate = iso => { const [year, month, day] = iso.split("-").map(Number); return new Date(year, month - 1, day); };
const shortDate = date => date.toLocaleDateString("en-US", { month: "short", day: "numeric" });

async function fetchSummary(key) {
  const request = new Request(`${API}/api/widget/summary?today=${isoDate(new Date())}`);
  request.headers = { Authorization: `Bearer ${key}` };
  request.timeoutInterval = 20;
  const body = await request.loadString();
  const status = request.response.statusCode;
  if (status === 401) return { cancelled: true };
  if (status !== 200) throw new Error(`MoneyFlow answered with ${status}`);
  return { data: JSON.parse(body) };
}

// The free server sleeps when idle, so the first request can time out while waking it. The last good numbers stand in until then.
async function load() {
  if (!Keychain.contains(KEY)) return { message: "Open Scriptable and run this script to add your widget key." };
  try {
    const result = await fetchSummary(Keychain.get(KEY));
    if (result.cancelled) {
      if (Keychain.contains(CACHE)) Keychain.remove(CACHE);
      return { message: "This widget key was cancelled. Run the script in Scriptable to add a new one." };
    }
    Keychain.set(CACHE, JSON.stringify({ at: Date.now(), data: result.data }));
    return { data: result.data };
  } catch (error) {
    if (!Keychain.contains(CACHE)) return { message: "Can't reach MoneyFlow yet. Trying again soon.", retry: true };
    const saved = JSON.parse(Keychain.get(CACHE));
    const at = new Date(saved.at);
    const today = isoDate(at) === isoDate(new Date());
    return { data: saved.data, retry: true, asOf: `as of ${today ? at.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) : shortDate(at)}` };
  }
}

// ---------- Drawing ----------

// Whole dollars keep the widgets easy to read. Only single transactions show cents.
const money = (value, cents = 0) => {
  const amount = cents ? Number(value) : Math.round(Number(value));
  return `${amount < 0 ? "-" : ""}$${Math.abs(amount).toLocaleString("en-US", { minimumFractionDigits: cents, maximumFractionDigits: cents })}`;
};
// Long names are shortened here, so they can never push into the number beside them.
const clip = (value, length) => (value.length > length ? `${value.slice(0, length - 1).trimEnd()}…` : value);
const total = (items, field) => items.reduce((sum, item) => sum + Number(item[field]), 0);

function text(stack, value, size, color = INK, weight = "regular") {
  const node = stack.addText(String(value));
  node.font = { regular: Font.systemFont, medium: Font.mediumSystemFont, bold: Font.boldRoundedSystemFont }[weight](size);
  node.textColor = color;
  node.lineLimit = 1;
  node.minimumScaleFactor = 0.6;
  return node;
}

function column(parent) {
  const stack = parent.addStack();
  stack.layoutVertically();
  return stack;
}

function line(parent) {
  const stack = parent.addStack();
  stack.centerAlignContent();
  return stack;
}

const ICONS = {
  "Housing": "house.fill", "Food & groceries": "cart.fill", "Dining out": "fork.knife", "Transportation": "car.fill", "Shopping": "bag.fill",
  "Subscriptions": "play.rectangle.fill", "Utilities": "bolt.fill", "Insurance": "shield.fill", "Healthcare": "cross.case.fill", "Education": "book.fill",
  "Personal care": "sparkles", "Gifts & donations": "gift.fill", "Entertainment": "ticket.fill", "Transfer": "arrow.left.arrow.right"
};
const iconOf = category => ICONS[category] || "tag.fill";

function badge(parent, name, tone) {
  const circle = parent.addStack();
  circle.size = new Size(24, 24);
  circle.cornerRadius = 12;
  circle.backgroundColor = new Color(tone, 0.18);
  circle.centerAlignContent();
  const symbol = SFSymbol.named(name) || SFSymbol.named("circle.fill");
  const image = circle.addImage(symbol.image);
  image.imageSize = new Size(12, 12);
  image.tintColor = new Color(tone);
}

function canvas(width, height) {
  const context = new DrawContext();
  context.size = new Size(width, height);
  context.opaque = false;
  context.respectScreenScale = true;
  return context;
}

function bar(parent, share, tone, small) {
  const width = small ? 260 : 540;
  const context = canvas(width, 10);
  const fill = (length, color) => {
    const path = new Path();
    path.addRoundedRect(new Rect(0, 0, length, 10), 5, 5);
    context.addPath(path);
    context.setFillColor(color);
    context.fillPath();
  };
  fill(width, new Color("#ffffff", 0.14));
  if (share > 0) fill(Math.max(10, Math.min(1, share) * width), new Color(tone));
  parent.addImage(context.getImage()).applyFittingContentMode();
}

// A smooth line through the daily balances, with a soft fill under it.
function chart(parent, values, width, height) {
  const context = canvas(width, height);
  const low = Math.min(...values);
  const range = Math.max(...values) - low;
  const points = values.map((value, index) => new Point(3 + index * (width - 6) / (values.length - 1), range ? 4 + (height - 14) * (1 - (value - low) / range) : height / 2));
  const curve = path => {
    path.move(points[0]);
    points.slice(1).forEach((point, index) => {
      const middle = (points[index].x + point.x) / 2;
      path.addCurve(point, new Point(middle, points[index].y), new Point(middle, point.y));
    });
    return path;
  };
  const area = curve(new Path());
  area.addLine(new Point(width - 3, height));
  area.addLine(new Point(3, height));
  area.closeSubpath();
  context.addPath(area);
  context.setFillColor(new Color(BLUE, 0.16));
  context.fillPath();
  context.addPath(curve(new Path()));
  context.setStrokeColor(new Color(BLUE));
  context.setLineWidth(2.5);
  context.strokePath();
  parent.addImage(context.getImage()).applyFittingContentMode();
}

// A note is { text, tone }: the warning about a bank, or the time of saved numbers. The warning matters more, so it goes first.
function noteFor(data, asOf) {
  const problems = data.bank_problems || [];
  if (problems.length > 1) return { text: `${problems.length} banks need attention`, tone: RED };
  if (problems.length) return { text: clip(`${problems[0].problem === "sign_in" ? "Sign in" : "Not updating"}: ${problems[0].bank}`, 22), tone: RED };
  return asOf ? { text: asOf } : undefined;
}

const toneOf = note => (note.tone ? new Color(note.tone) : MUTED);

function header(parent, title, note) {
  const row = line(parent);
  text(row, title, 12, MUTED, "medium");
  row.addSpacer();
  if (note) text(row, note.text, 11, toneOf(note), note.tone ? "medium" : "regular");
}

// A row is { icon, label, value, share, tone }. Only rows with a share get a bar.
function rows(parent, items, limit, emptyText) {
  if (!items.length) {
    parent.addSpacer(10);
    text(parent, emptyText, 13);
    parent.addSpacer();
    return;
  }
  const shown = items.slice(0, limit);
  const gap = shown.length < limit ? 12 : 0; // 0: a full list spreads its rows evenly
  shown.forEach(item => {
    if (gap) parent.addSpacer(gap); else parent.addSpacer();
    const row = line(parent);
    badge(row, item.icon, item.tone || BLUE);
    row.addSpacer(10);
    const body = column(row);
    const words = line(body);
    text(words, clip(item.label, 20), 13, INK, "medium");
    words.addSpacer();
    text(words, item.value, 13, item.tone ? new Color(item.tone) : INK, "medium");
    if (item.share === undefined) return;
    body.addSpacer(3);
    bar(body, item.share, item.tone || BLUE);
  });
  if (gap) parent.addSpacer();
}

// One number that answers one question.
function stat(parent, { icon, title, value, caption, share, tone }, note) {
  const top = line(parent);
  badge(top, icon, tone || BLUE);
  top.addSpacer(7);
  text(top, title, 12, MUTED, "medium");
  parent.addSpacer();
  text(parent, value, 28, INK, "bold");
  parent.addSpacer(1);
  if (note) text(parent, note.text, 12, toneOf(note));
  else text(parent, clip(caption, 22), 12, tone ? new Color(tone) : MUTED);
  if (share === undefined) return;
  parent.addSpacer(8);
  bar(parent, share, tone || BLUE, true);
}

// ---------- Views ----------
// one() is the single number in a small widget. all() is the short list in the larger ones.

function dueText(bill) {
  const days = Math.round((localDate(bill.next_due) - localDate(isoDate(new Date()))) / 86400000);
  return days < 0 ? "Overdue" : days === 0 ? "Today" : days === 1 ? "Tomorrow" : shortDate(localDate(bill.next_due));
}

const signed = item => ({ income: "+", expense: "-", transfer: "" })[item.type] + money(item.amount, 2);
const over = item => Number(item.spent) > Number(item.limit);
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
const below = value => (Number(value) < 0 ? RED : undefined);
const transaction = item => ({ icon: item.type === "income" ? "arrow.down.left" : iconOf(item.category), label: item.name, value: signed(item), tone: item.type === "income" ? GREEN : undefined });

const VIEWS = {
  overview: {
    one: data => ({ icon: "calendar", title: "Left over", value: money(data.margin), caption: `${money(data.spending)} spent`, share: Number(data.income) ? data.spending / data.income : undefined, tone: below(data.margin) })
  },
  transactions: {
    title: "Recent transactions", empty: "No transactions yet",
    one: data => { const { icon, value, tone } = transaction(data.recent[0]); return { icon, title: "Latest", value, tone, caption: data.recent[0].name }; },
    all: data => data.recent.map(transaction)
  },
  budgets: {
    title: "Budgets", empty: "No budgets yet",
    one: data => {
      // Budgets named after no spending category can't be counted, so they are left out of the total.
      const items = data.budgets.filter(item => item.spent !== null);
      if (!items.length) return { icon: "chart.pie.fill", title: "Budgets", value: "–", caption: "No category match" };
      const limit = total(items, "limit"); const spent = total(items, "spent"); const count = items.filter(over).length;
      return { icon: "chart.pie.fill", title: spent > limit ? "Over budget" : "Budget left", value: money(Math.abs(limit - spent)), caption: count ? `${count} over limit` : `of ${money(limit)}`, share: spent / limit, tone: count ? RED : undefined };
    },
    all: data => {
      const used = item => (item.spent === null ? -1 : item.spent / item.limit);
      return [...data.budgets].sort((a, b) => used(b) - used(a)).map(item => item.spent === null
        ? { icon: "questionmark", label: item.category, value: "No match", share: 0 }
        : { icon: iconOf(item.category), label: item.category, value: `${money(Math.abs(item.limit - item.spent))} ${over(item) ? "over" : "left"}`, share: used(item), tone: over(item) ? RED : undefined });
    }
  },
  balances: {
    title: "Accounts", empty: "No accounts yet",
    all: data => data.accounts.map(item => ({ icon: Number(item.balance) < 0 ? "creditcard.fill" : "building.columns.fill", label: item.name, value: money(item.balance), tone: below(item.balance) }))
  },
  spending: {
    title: "Spent this month", empty: "Nothing spent yet",
    one: data => ({ icon: iconOf(data.categories[0].name), title: "Spent", value: money(data.spending), caption: `Most: ${data.categories[0].name}` }),
    all: data => data.categories.map(item => ({ icon: iconOf(item.name), label: item.name, value: money(item.amount), share: item.amount / data.spending }))
  },
  bills: {
    byHand: true, // No bank feeds this view, so a bank problem is not shown on it.
    title: "Next bills", empty: "No upcoming bills",
    one: data => { const bill = data.bills[0]; const due = dueText(bill); return { icon: iconOf(bill.category), title: due === "Overdue" ? due : `Due ${due.replace("To", "to")}`, value: money(bill.amount), caption: bill.name, tone: due === "Overdue" ? RED : undefined }; },
    all: data => data.bills.map(bill => { const due = dueText(bill); return { icon: iconOf(bill.category), label: bill.name, value: `${due} · ${money(bill.amount)}`, tone: due === "Overdue" ? RED : undefined }; })
  },
  goals: {
    byHand: true,
    title: "Goals and loans", empty: "No goals or loans yet",
    one: data => {
      if (!data.goals.length) return { icon: "banknote.fill", title: "Loans left", value: money(total(data.loans, "remaining_balance")), caption: plural(data.loans.length, "loan") };
      const target = total(data.goals, "target_amount"); const saved = total(data.goals, "current_amount");
      return { icon: "target", title: "Goals", value: `${Math.floor(saved / target * 100)}%`, caption: `${money(saved)} saved`, share: saved / target, tone: GREEN };
    },
    all: data => [
      ...data.goals.map(item => ({ icon: "target", label: item.name, value: `${Math.floor(item.current_amount / item.target_amount * 100)}%`, share: item.current_amount / item.target_amount, tone: GREEN })),
      ...data.loans.map(item => ({ icon: "banknote.fill", label: item.name, value: `${money(item.remaining_balance)} left` }))
    ]
  }
};

function balance(parent, data, note, height) {
  header(parent, "Total balance", note);
  parent.addSpacer(2);
  const row = line(parent);
  text(row, money(data.balance), 30, INK, "bold");
  row.addSpacer();
  const margin = Number(data.margin);
  const pill = row.addStack();
  pill.setPadding(4, 9, 4, 9);
  pill.cornerRadius = 11;
  pill.backgroundColor = new Color(margin < 0 ? RED : GREEN, 0.18);
  text(pill, `${margin < 0 ? "" : "+"}${money(margin)} this month`, 11, new Color(margin < 0 ? RED : GREEN), "medium");
  if (height > 50) parent.addSpacer(10); else parent.addSpacer();
  chart(parent, data.trend.map(Number), 300, height);
}

function listView(parent, data, view, limit, note) {
  header(parent, view.title, note);
  rows(parent, view.all(data), limit, view.empty);
}

function build(result, name, size) {
  const widget = new ListWidget();
  const gradient = new LinearGradient();
  gradient.colors = CARD.map(color => new Color(color));
  gradient.locations = [0, 1];
  gradient.startPoint = new Point(0, 0);
  gradient.endPoint = new Point(1, 1);
  widget.backgroundGradient = gradient;
  widget.setPadding(14, 16, 14, 16);
  widget.url = DASHBOARD;
  widget.refreshAfterDate = new Date(Date.now() + (result.retry ? 5 : 30) * 60000);
  const { data, asOf, message } = result;
  const view = VIEWS[name];
  const note = data && noteFor(view.byHand && size !== "extraLarge" ? {} : data, asOf);
  if (message) {
    text(widget, "MoneyFlow", 15, INK, "bold");
    widget.addSpacer(6);
    text(widget, message, 12, MUTED).lineLimit = 6;
    widget.addSpacer();
  } else if (size === "small") {
    if (view.all && !view.all(data).length) listView(widget, data, view, 1);
    else if (name === "balances") {
      header(widget, "Total balance");
      widget.addSpacer(2);
      text(widget, money(data.balance), 28, INK, "bold");
      if (note) text(widget, note.text, 11, toneOf(note));
      widget.addSpacer();
      chart(widget, data.trend.map(Number), 124, 40);
    } else stat(widget, view.one(data), note);
  } else if (size === "extraLarge") {
    const columns = widget.addStack();
    columns.topAlignContent();
    const left = column(columns);
    columns.addSpacer(32);
    const right = column(columns);
    balance(left, data, note, 64);
    left.addSpacer(16);
    listView(left, data, VIEWS.spending, 3);
    if (name === "overview") {
      listView(right, data, VIEWS.budgets, 3);
      right.addSpacer(16);
      listView(right, data, VIEWS.transactions, 3);
    } else listView(right, data, view, 6);
  } else if (name === "overview") {
    balance(widget, data, note, size === "large" ? 64 : 44);
    if (size === "large") {
      widget.addSpacer(16);
      listView(widget, data, VIEWS.spending, 3);
    }
  } else listView(widget, data, view, size === "medium" ? 3 : 6, note);
  return widget;
}

// ---------- Running in the app ----------

async function notify(title, message) {
  const alert = new Alert();
  alert.title = title;
  alert.message = message;
  alert.addAction("OK");
  await alert.presentAlert();
}

async function addKey() {
  const alert = new Alert();
  alert.title = "Add your widget key";
  alert.message = "In MoneyFlow, open the profile menu, choose iPhone & iPad widgets, then create a key and paste it here.";
  alert.addSecureTextField("mfw_…");
  alert.addAction("Save");
  alert.addCancelAction("Cancel");
  if (await alert.presentAlert() === -1) return;
  const key = alert.textFieldValue(0).trim();
  if (!/^mfw_[0-9a-f]{64}$/.test(key)) return notify("That isn't a widget key", "Copy the whole key from MoneyFlow. It starts with mfw_.");
  try {
    const request = await fetchSummary(key);
    if (request.cancelled) return notify("Key not accepted", "It may have been cancelled. Create a new one in MoneyFlow.");
  } catch (error) {
    return notify("Can't reach MoneyFlow", "The server may be waking up. Wait a minute, then run the script again.");
  }
  Keychain.set(KEY, key);
  await notify("Connected", "Now add a Scriptable widget to your Home Screen and choose this script.");
}

async function menu() {
  const views = Object.keys(VIEWS);
  const alert = new Alert();
  alert.title = "MoneyFlow widgets";
  alert.message = "Preview a widget, or change the key on this device.";
  views.forEach(view => alert.addAction(`Preview ${view}`));
  alert.addAction("Replace key");
  alert.addDestructiveAction("Remove key from this device");
  alert.addCancelAction("Close");
  const choice = await alert.presentSheet();
  if (choice === -1) return;
  if (choice < views.length) return build(await load(), views[choice], "large").presentLarge();
  if (choice === views.length) return addKey();
  [KEY, CACHE].forEach(name => { if (Keychain.contains(name)) Keychain.remove(name); });
  await notify("Key removed", "To stop it working everywhere, cancel it in MoneyFlow too.");
}

if (config.runsInWidget) {
  const wanted = String(args.widgetParameter || "").trim().toLowerCase();
  const size = ["medium", "large", "extraLarge"].includes(config.widgetFamily) ? config.widgetFamily : "small";
  Script.setWidget(build(await load(), VIEWS[wanted] ? wanted : "overview", size));
} else if (Keychain.contains(KEY)) await menu();
else await addKey();
Script.complete();

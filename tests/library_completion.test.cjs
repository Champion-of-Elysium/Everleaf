const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {resolve} = require("node:path");
const {test} = require("node:test");
const {runInNewContext} = require("node:vm");

const script = readFileSync(resolve(__dirname, "../planner/static/app.js"), "utf8");

function completionForm(fetch, totals = []) {
    let change;
    const checkbox = {
        checked: false, disabled: false,
        addEventListener(event, handler) { if (event === "change") change = handler; },
    };
    const error = {hidden: true};
    const form = {
        // HTML forms expose named controls as properties, masking the action URL.
        action: {name: "action", value: "completion"},
        elements: {done: checkbox},
        getAttribute(name) { return name === "action" ? "/library/package/2/?section=Data+Structures" : null; },
    };
    runInNewContext(script, {
        document: {
            querySelector(selector) { return selector === "#completion-error" ? error : null; },
            querySelectorAll(selector) {
                if (selector === ".material-check") return [form];
                if (selector === "[data-video-name]") return totals;
                return [];
            },
        },
        FormData: class {
            constructor(source) { this.done = source.elements.done.checked; }
        },
        fetch,
    });
    return {checkbox, error, change: () => change()};
}

test("checking and unchecking post to the form URL despite its action input", async () => {
    const requests = [];
    const ui = completionForm(async (url, options) => {
        requests.push({url, options});
        assert.equal(ui.checkbox.disabled, true);
        return {ok: true, json: async () => ({done: options.body.done})};
    });
    for (const checked of [true, false]) {
        ui.checkbox.checked = checked;
        await ui.change();
        const {url, options} = requests.at(-1);
        assert.equal(url, "/library/package/2/?section=Data+Structures");
        assert.equal(options.method, "POST");
        assert.equal(options.headers.Accept, "application/json");
        assert.equal(options.body.done, checked);
        assert.equal(ui.checkbox.checked, checked);
        assert.equal(ui.checkbox.disabled, false);
        assert.equal(ui.error.hidden, true);
    }
});

test("video progress updates after checking and unchecking, and stays unchanged after failure", async () => {
    const total = {textContent: "00:03:00"};
    const completed = {textContent: "00:00:00"};
    const row = {
        dataset: {videoName: "Trees"},
        querySelector(selector) { return selector === "[data-video-total]" ? total : completed; },
    };
    let fail = false;
    const ui = completionForm(async (url, options) => ({
        ok: !fail,
        json: async () => ({done: options.body.done, video_totals: [{
            name: "Trees", total: "00:03:00", completed: options.body.done ? "00:01:00" : "00:00:00",
        }]}),
    }), [row]);
    for (const checked of [true, false]) {
        ui.checkbox.checked = checked;
        await ui.change();
        assert.equal(completed.textContent, checked ? "00:01:00" : "00:00:00");
        assert.equal(total.textContent, "00:03:00");
    }
    fail = true;
    ui.checkbox.checked = true;
    await ui.change();
    assert.equal(ui.checkbox.checked, false);
    assert.equal(completed.textContent, "00:00:00");
});

test("a failed save restores the checkbox and reports the error", async () => {
    const ui = completionForm(async () => ({ok: false}));
    ui.checkbox.checked = true;
    await ui.change();
    assert.equal(ui.checkbox.checked, false);
    assert.equal(ui.checkbox.disabled, false);
    assert.equal(ui.error.hidden, false);
});

test("the date modal submits the selected item ID without colliding with the collection item method", () => {
    const item = {value: ""};
    const date = {value: "", focus() { this.focused = true; }};
    let open, close;
    const button = {
        dataset: {item: "42"},
        addEventListener(event, handler) { open = handler; },
    };
    const form = {
        elements: {
            // HTMLFormControlsCollection.item is a method, even with an input named item.
            item() {}, completion_date: date,
            namedItem(name) { return name === "item" ? item : date; },
        },
        reset() { item.value = ""; date.value = ""; },
        querySelectorAll() { return []; },
    };
    const dialog = {
        querySelector() { return form; },
        querySelectorAll() { return [{addEventListener(event, handler) { close = handler; }}]; },
        hasAttribute() { return false; },
        showModal() { this.open = true; },
        close() { this.open = false; },
    };
    runInNewContext(script, {
        document: {
            querySelector(selector) { return selector === "#completion-date-dialog" ? dialog : null; },
            querySelectorAll(selector) { return selector === "[data-completion-date]" ? [button] : []; },
        },
    });
    open();
    assert.equal(item.value, "42");
    assert.equal(form.elements.item.value, undefined);
    assert.equal(dialog.open, true);
    assert.equal(date.focused, true);
    close();
    button.dataset.item = "73";
    open();
    assert.equal(item.value, "73");
    assert.equal(dialog.open, true);
});

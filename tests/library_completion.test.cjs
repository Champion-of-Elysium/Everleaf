const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {resolve} = require("node:path");
const {test} = require("node:test");
const {runInNewContext} = require("node:vm");

const script = readFileSync(resolve(__dirname, "../planner/static/app.js"), "utf8");

function completionForm(fetch) {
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
            querySelectorAll(selector) { return selector === ".material-check" ? [form] : []; },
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

test("a failed save restores the checkbox and reports the error", async () => {
    const ui = completionForm(async () => ({ok: false}));
    ui.checkbox.checked = true;
    await ui.change();
    assert.equal(ui.checkbox.checked, false);
    assert.equal(ui.checkbox.disabled, false);
    assert.equal(ui.error.hidden, false);
});

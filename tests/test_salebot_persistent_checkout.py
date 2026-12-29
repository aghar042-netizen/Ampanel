import json

from salebot import SaleBot


class Log:
    def warning(self, *args, **kwargs):
        pass

    def exception(self, *args, **kwargs):
        pass


def make_bot(store, calls=None):
    calls = calls if calls is not None else []

    def get(key):
        return store.get(key, "")

    def put(values):
        store.update(values)

    def passthrough(value):
        return value

    def call(*args, **kwargs):
        calls.append((args, kwargs))
        return 200, {"ok": True, "result": []}

    def api(*args, **kwargs):
        return 200, {}

    return SaleBot(get, put, passthrough, passthrough, call, api, Log()), calls


def test_checkout_draft_survives_bot_restart_and_can_be_cleared():
    store = {}
    bot, _ = make_bot(store)
    plan = {"pid": "p1", "amount": 99000, "gb": 10, "days": 30}
    bot.waiting["12345"] = (None, plan)

    restarted, _ = make_bot(store)
    assert restarted.waiting["12345"] == (None, plan)
    restarted.waiting.pop("12345")
    assert "12345" not in json.loads(store["salebot_waiting"])


def test_inline_button_label_override_is_applied_by_callback_prefix():
    store = {}
    bot, calls = make_bot(store)
    bot.store("sales", {"menu": {"button_overrides": [
        {"key": "cb:ok", "label": "تأیید نهایی", "style": "success"}
    ]}})
    bot.send("12345", "test", keys=[[('Approve', 'ok:abc123')]])
    markup = calls[-1][1]["json"]["reply_markup"]
    assert markup["inline_keyboard"][0][0]["text"] == "تأیید نهایی"

# TradingView webhook examples (Python and Node.js)

A small receiver for TradingView alerts, written once in Python and once in Node.js. TradingView posts the text of an alert to your server. The receiver checks it, prints the order and leaves the trading to you: your own broker code goes into one function called `handle`.

Both versions use only what comes with the language, so there is nothing to install.

| File | What it does |
|---|---|
| `python/receiver.py` | The receiver in Python |
| `node/receiver.mjs` | The same receiver in Node.js |
| `pine/webhook_strategy.pine` | A Pine Script v6 strategy that reports its orders in this format |
| `test.py` | Starts both receivers on your computer and sends them good, bad and repeated alerts |

## Start the receiver

Make a random secret first, then start one of the two versions with it.

```
python -c "import secrets; print(secrets.token_urlsafe(24))"
export WEBHOOK_SECRET=the-text-from-the-first-command
python python/receiver.py 8080
```

For Node.js the last line is `node node/receiver.mjs 8080`. In PowerShell you set the secret with `$env:WEBHOOK_SECRET = "..."`.

The receiver listens on 127.0.0.1, or on the address you give after the port. TradingView needs a public one. So put a web server with HTTPS in front of it, because the secret travels inside the message. With [Caddy](https://caddyserver.com/docs/command-line) it takes one command, as soon as the domain points to your server:

```
caddy reverse-proxy --from hooks.example.com --to 127.0.0.1:8080
```

`https://hooks.example.com/` is then the webhook URL of your alert.

## Alert messages to copy

Paste one line into the Message box of the alert and replace `YOUR-SECRET`. TradingView fills in the parts in double braces when the alert fires.

A buy from a price or indicator alert, with the distances in points:

```json
{"secret":"YOUR-SECRET","key":"gold@1","type":"buy","symbol":"{{ticker}}","price":"{{close}}","sl_points":250,"tp_points":500,"time":"{{time}}"}
```

Every order of a strategy that is always either long or short:

```json
{"secret":"YOUR-SECRET","key":"gold@1","type":"{{strategy.order.action}}","symbol":"{{ticker}}","time":"{{timenow}}"}
```

Close the buys of that key:

```json
{"secret":"YOUR-SECRET","key":"gold@1","type":"buyclose","symbol":"{{ticker}}","time":"{{timenow}}"}
```

| Field | Value |
|---|---|
| `secret` | The random text that the server knows too |
| `key` | Your name for the strategy, such as `gold@1` |
| `type` | `buy`, `sell`, `buyclose` or `sellclose` |
| `symbol` | The market. Your broker may use another name than the chart |
| `time` or `id` | Tells one alert from the next |
| `price`, `sl`, `tp`, `sl_points`, `tp_points` | Optional positive numbers, with or without quotes |

Watch out for `{{strategy.order.action}}`. When a strategy closes a long position, that order is a `sell` as well, so the second message would open a short trade. The Pine example avoids this. It sets its own `alert_message` for each order and sends `buyclose` for an exit.

TradingView can fill the Message box from the script itself. If you see other text there, copy the line that starts with `//@strategy_alert_message`, without that first word. Your secret goes into the box and stays out of the script, so you can still share the code. `test.py` checks the messages that the script builds, but only TradingView can compile the script itself.

## What the receiver checks

The secret is compared in constant time, and nothing else in the message is used before that. A body over 4096 bytes is refused without reading it. A wrong `type`, a stop that is not a number or a missing `time` gets a 400 answer with the reason, and you see the status in TradingView's alert log.

Accepted alerts are saved in `seen_alerts.txt`, in the folder you start the receiver from. The same `key`, `type`, `symbol` and `time` never count twice, also after a restart. Use `{{time}}` (the time of the bar) if one order per bar and direction is enough. `{{timenow}}` is the second in which the alert fired, so it allows several orders in one bar.

TradingView gets its answer first, and `handle` runs afterwards, one order at a time. If the program stops in between, that order is lost. You miss a trade then, but you never get it twice.

With `TRADINGVIEW_ONLY=1` the receiver refuses every sender that is not on TradingView's list. This is for a receiver that faces the internet itself. Behind a proxy all requests seem to come from the proxy, so leave the switch off there and put the four addresses into the proxy or the firewall.

## What TradingView demands

We read these rules on 23 December 2026.

- Webhooks are part of the [paid plans](https://www.tradingview.com/pricing/). The free Basic plan has none.
- Two-factor authentication must be on in your account.
- Only ports 80 and 443 work, and IPv6 does not.
- Your server has three seconds to answer. After that the request is cancelled.
- After an answer from 500 to 599, except 504, the alert [comes again](https://www.tradingview.com/support/solutions/43000735201-webhook-resubmission/) after 5 seconds, up to three times.
- The requests come from 52.89.214.238, 34.212.75.30, 54.218.53.128 and 52.32.178.7. Compare them with the help page before you use them.
- Logins and passwords do not belong in an alert message. The secret here opens nothing except this receiver, and you can change it at any time.

Over HTTPS, TradingView also shows a [certificate](https://www.tradingview.com/support/solutions/43000680459-webhook-authentication/) that your web server can check. Both the address and the certificate only prove that the request comes from TradingView. Any TradingView user can send an alert to your server, so the secret is what tells your alerts from the others.

## Read more

- [TradingView webhook example for MT5](https://algodevelop.com/tradingview-webhook-example-mt5/): the fields explained, and how an Expert Advisor turns the message into an order
- [How to configure webhook alerts](https://www.tradingview.com/support/solutions/43000529348-how-to-configure-webhook-alerts/), TradingView's help page
- [All placeholders](https://www.tradingview.com/support/solutions/43000531021-how-to-use-a-variable-value-in-alert/) for alert messages
- [Alerts in Pine Script](https://www.tradingview.com/pine-script-docs/concepts/alerts/), the official manual

Written by [AlgoDevelop](https://algodevelop.com/). Trading is risky and these files are examples, so test on a demo account first. The code is under the MIT licence.

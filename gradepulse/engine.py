import requests


def check(provider, store):
    try:
        return store.apply(provider.fetch())
    except Exception as exc:
        store.failure(type(exc).__name__)
        raise


def message(event):
    old = event['old_value'] if event['old_value'] is not None else '—'
    new = event['new_value'] if event['new_value'] is not None else '—'
    return (f"GradePulse #{event['id']}\n{event['course_name']} ({event['course_id']})\n"
            f"{event['assessment_name']}: {old} → {new}")


class Telegram:
    def __init__(self, token, chat):
        if not token or not chat:
            raise ValueError('Telegram configuration missing')
        self.token, self.chat = token, chat

    def send(self, event):
        try:
            response = requests.post(f'https://api.telegram.org/bot{self.token}/sendMessage',
                json={'chat_id': self.chat, 'text': message(event)}, timeout=(5, 15), allow_redirects=False)
            if response.status_code != 200 or response.json().get('ok') is not True:
                raise RuntimeError('Telegram rejected notification')
        except Exception:
            raise RuntimeError('Telegram delivery failed') from None


class Console:
    def send(self, event):
        # Demo only: do not print private grades in worker logs.
        print(f"Demo notification delivered: event #{event['id']}", flush=True)


def deliver(store, notifier, limit=100):
    count = 0
    for _ in range(limit):
        event = store.claim()
        if event is None:
            break
        try:
            notifier.send(event)
        except Exception:
            store.finish(event, False)
        else:
            store.finish(event, True)
            count += 1
    return count

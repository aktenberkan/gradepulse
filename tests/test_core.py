from dataclasses import replace
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
from gradepulse.models import Grade, SnapshotError
from gradepulse.store import Store
from gradepulse.engine import check, deliver, Telegram, message
from gradepulse.api import create_app


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'test.db')


@pytest.fixture
def rows():
    return [Grade('C1','Algorithms','m1','Midterm',None), Grade('C1','Algorithms','m2','Midterm','70')]


def test_baseline_and_unchanged(store, rows):
    assert store.apply(rows) == 0
    assert store.apply(rows) == 0
    assert len(store.grades()) == 2
    assert store.events() == []


def test_change_and_duplicate_assessment_names(store, rows):
    store.apply(rows)
    changed = [replace(rows[0], value='90'), rows[1]]
    assert store.apply(changed) == 1
    assert store.apply(changed) == 0
    event = store.events()[0]
    assert event['assessment_id'] == 'm1'
    assert event['old_value'] is None
    assert event['new_value'] == '90'
    assert '— → 90' in message(event)


def test_later_new_assessment(store, rows):
    store.apply(rows)
    assert store.apply(rows + [Grade('C2','Math','f','Final','80')]) == 1


@pytest.mark.parametrize('kind', ['empty','missing','duplicate','bad'])
def test_reject_partial_or_invalid(store, rows, kind):
    store.apply(rows)
    bad = {'empty': [], 'missing': rows[:1], 'duplicate': rows+[rows[0]], 'bad': [replace(rows[0], value=''),rows[1]]}[kind]
    before = store.grades()
    with pytest.raises(SnapshotError):
        store.apply(bad)
    assert store.grades() == before
    assert not store.events()


def test_mass_blank_rejected(store, rows):
    store.apply([replace(rows[0], value='80'), rows[1]])
    with pytest.raises(SnapshotError):
        store.apply([replace(r,value=None) for r in rows])


def test_provider_failure_keeps_snapshot(store, rows):
    store.apply(rows)
    provider = Mock()
    provider.fetch.side_effect = RuntimeError('private URL or credentials')
    with pytest.raises(RuntimeError):
        check(provider,store)
    assert store.status()['error_type'] == 'RuntimeError'
    assert len(store.grades()) == 2
    assert 'private URL' not in str(store.status())


def test_outbox_retry_survives_restart(store, rows):
    store.apply(rows)
    store.apply([replace(rows[0],value='90'),rows[1]])
    notifier = Mock()
    notifier.send.side_effect = RuntimeError('failure')
    assert deliver(store,notifier) == 0
    restarted = Store(store.path)
    assert restarted.status()['pending_notifications'] == 1
    assert restarted.claim() is None
    with restarted.connection() as c:
        c.execute('UPDATE events SET next_attempt=0')
    notifier.send.side_effect = None
    assert deliver(restarted,notifier) == 1
    assert restarted.events()[0]['attempts'] == 2
    assert restarted.status()['pending_notifications'] == 0
    assert deliver(restarted,notifier) == 0


def test_claim_lease_prevents_duplicate_worker(store,rows):
    store.apply(rows)
    store.apply([replace(rows[0],value='90'),rows[1]])
    event = store.claim()
    assert event
    assert Store(store.path).claim() is None
    store.finish(event, True)
    assert store.claim() is None


def test_api_requires_auth_and_exposes_status(store,rows):
    store.apply(rows)
    client = TestClient(create_app(store,password='test-password'))
    assert client.get('/health').status_code == 200
    for path in ['/', '/api/grades','/api/events','/api/status']:
        assert client.get(path).status_code == 401
        assert client.get(path,auth=('gradepulse','wrong')).status_code == 401
        r = client.get(path,auth=('gradepulse','test-password'))
        assert r.status_code == 200
        assert r.headers['cache-control'] == 'no-store'
    assert len(client.get('/api/grades',auth=('gradepulse','test-password')).json()) == 2
    assert client.get('/api/events?limit=501',auth=('gradepulse','test-password')).status_code == 422


def test_missing_password_fails_closed(store):
    assert TestClient(create_app(store,password='')).get('/api/grades').status_code == 503


def test_telegram_mocked_http(monkeypatch):
    post = Mock()
    post.return_value.status_code = 200
    post.return_value.json.return_value = {'ok': True}
    monkeypatch.setattr('gradepulse.engine.requests.post',post)
    event = dict(id=1,course_name='Algorithms',course_id='C1',assessment_name='Midterm',old_value=None,new_value='90')
    Telegram('fake-token','fake-chat').send(event)
    assert post.call_args.kwargs['json']['chat_id'] == 'fake-chat'
    assert '— → 90' in post.call_args.kwargs['json']['text']
    post.return_value.json.return_value = {'ok': False}
    with pytest.raises(RuntimeError, match='Telegram delivery failed'):
        Telegram('fake-token','fake-chat').send(event)


def test_demo_delivery_cannot_be_mixed_with_real(store):
    store.set_delivery_mode('demo')
    with pytest.raises(ValueError):
        store.set_delivery_mode('telegram')

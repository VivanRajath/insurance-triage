"""Client records: every submission for one business in one place, and never under the wrong business."""
import uuid

from tests.conftest import SAMPLES
from tests.test_zz_simple import pdf


def form(name, fein):
    return pdf("Commercial Insurance Application", f"Applicant name: {name}", f"FEIN: {fein}")


def fresh():
    """A name and a tax number no other test uses."""
    n = uuid.uuid4().int
    return f"Example {uuid.uuid4().hex[:8]} Bakery Inc", f"{n % 90 + 10}-{n // 100 % 10_000_000:07d}"


def send(flow, name, fein, **data):
    r = flow.c["assistant"].post("/api/submissions", data={"broker": "Test Broker", **data}, files=[("files", ("form.pdf", form(name, fein)))])
    assert r.status_code == 201, r.text
    return flow.wait(r.json()["id"])


def client(flow, cid):
    return flow.c["underwriter"].get(f"/api/clients/{cid}").json()


def flagged(d):
    return [f["explanation"] for f in d["findings"] if f["criterion"] == "Check the client record"]


def test_submissions_for_one_business_collect_under_one_client(flow, stub):
    name, fein = fresh()
    a = send(flow, name, fein, broker="First Broker")
    b = send(flow, name.upper().replace(" INC", ", Inc."), fein, broker="Second Broker")
    assert a["client_id"] and a["client_id"] == b["client_id"] and a["client_reference"].startswith("CL-")
    c = client(flow, a["client_id"])
    assert {s["id"] for s in c["submissions"]} == {a["id"], b["id"]} and len(c["documents"]) == 2 and c["fein"] == fein
    listed = next(x for x in flow.c["underwriter"].get("/api/clients").json()["clients"] if x["id"] == c["id"])
    assert (listed["submissions"], listed["open"], listed["brokers"]) == (2, 2, ["First Broker", "Second Broker"])
    assert not flagged(a) and not flagged(b)


def test_same_name_with_another_tax_number_stays_apart(flow, stub):
    name, fein = fresh()
    a, b = send(flow, name, fein), send(flow, name, fresh()[1])
    assert a["client_id"] != b["client_id"]
    assert a["client_reference"] in flagged(b)[0]


def test_a_client_made_first_receives_its_submissions(flow, stub):
    name, fein = fresh()
    r = flow.c["assistant"].post("/api/clients", json={"name": name, "email": "office@bakery.example"})
    assert r.status_code == 201 and r.json()["reference"].startswith("CL-")
    d = send(flow, name, fein)
    assert d["client_id"] == r.json()["id"] and client(flow, d["client_id"])["fein"] == fein  # learned from the application
    assert any("New" not in e["summary"] and "created" in e["summary"] for e in client(flow, d["client_id"])["activity"])


def test_a_chosen_client_is_kept_and_a_mismatch_is_shown(flow, stub):
    (mine, _), (other, fein) = fresh(), fresh()
    cid = flow.c["assistant"].post("/api/clients", json={"name": mine}).json()["id"]
    d = send(flow, other, fein, client_id=cid)
    assert d["client_id"] == cid and other in flagged(d)[0]
    assert client(flow, cid)["fein"] == ""  # another business's number is not copied onto it


def test_a_person_can_move_a_submission_and_it_is_recorded(flow, stub):
    d = send(flow, *fresh())
    cid = flow.c["assistant"].post("/api/clients", json={"name": fresh()[0]}).json()["id"]
    url = f"/api/submissions/{d['id']}/client"
    assert flow.c["assistant"].post(url, json={"client_id": cid, "reason": "short"}).status_code == 422
    assert flow.c["admin"].post(url, json={"client_id": cid, "reason": "The broker confirmed it"}).status_code == 403
    assert flow.c["assistant"].post(url, json={"client_id": cid, "reason": "The broker confirmed it"}).status_code == 200
    assert flow.get(d)["client_id"] == cid
    trail = flow.c["underwriter"].get(f"/api/submissions/{d['id']}/audit").json()
    assert [e for e in trail if e["event"] == "submission.client"][-1]["data"]["previous_client_id"] == d["client_id"]


def test_duplicates_and_bad_numbers_are_refused(flow, stub):
    name, fein = fresh()
    post = lambda **b: flow.c["assistant"].post("/api/clients", json=b)  # noqa: E731
    first = post(name=name, fein=fein)
    assert first.status_code == 201
    assert post(name=fresh()[0], fein=fein).status_code == 409
    assert post(name=name.lower()).status_code == 409
    assert post(name=fresh()[0], fein="123").status_code == 400
    assert post(name=name, fein=fresh()[1]).status_code == 201  # two tax numbers: two businesses
    assert flow.c["admin"].post("/api/clients", json={"name": fresh()[0]}).status_code == 403
    changed = flow.c["assistant"].put(f"/api/clients/{first.json()['id']}", json={"name": name, "fein": fein, "email": "a@b.example"})
    assert changed.status_code == 200 and changed.json()["email"] == "a@b.example"


def test_an_unclear_name_waits_for_a_person(flow, stub):
    name, fein = fresh()
    for number in (fein, fresh()[1]):
        flow.c["assistant"].post("/api/clients", json={"name": name, "fein": number})
    d = send(flow, name, "not given")
    assert d["client_id"] is None and "More than one client" in flagged(d)[0]
    assert d["id"] in [s["id"] for s in flow.c["underwriter"].get("/api/clients").json()["unfiled"]]


def test_two_submissions_at_once_make_one_client(flow, stub):
    from concurrent.futures import ThreadPoolExecutor
    name, fein = fresh()
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: send(flow, name, fein), range(2))
    assert a["client_id"] and a["client_id"] == b["client_id"]


def test_the_samples_file_themselves(flow, stub):
    assert SAMPLES.exists()
    d = flow.submit("1")
    assert d["client_name"] == "Bluestem Office Partners LLC" and not flagged(d)

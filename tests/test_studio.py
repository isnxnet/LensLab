from pathlib import Path
from types import SimpleNamespace
import json

import cv2
import numpy as np
import pytest

from lenslab.library.monitor import FolderMonitor
from lenslab.services.experiments import measure, summarize, export_record, OPTICS, RESPONSES, response
from lenslab.services.imaging import (capture, compose, encode, linear_rgb, register, render, scopes)


def test_paged_rows_and_bulk_stats(repository, imported, context):
    with repository.db.connect() as db:
        db.executemany("INSERT INTO photos(path,filename,size,mtime_ns,width,height) VALUES(?,?,1,0,1,1)",
                       [(str(i),f"extra-{i:05d}") for i in range(2005)])
    assert repository.query(count_only=True) == 2006
    page = repository.query(limit=1000, offset=2000)
    assert len(page) == 6 and page[-1].id == imported.id
    summary = dict(quality=dict(score=80,issues=[]), sharpness=dict(laplacian=123), noise=dict(luminance_sigma=2))
    repository.save_analysis(imported.id,"one",summary)
    assert repository.analysis_summary(repository.query(),context) == {
        imported.id:dict(sharpness=dict(laplacian=123), noise=dict(luminance_sigma=2))}


def test_precision_and_radiance(tmp_path, imported, context):
    gradient = np.linspace(0,1,4096,dtype="f").reshape(32,128)
    a = np.repeat(gradient[..., None], 3, axis=2)
    source = tmp_path/"precision.png"
    cv2.imwrite(str(source), encode(a))
    p = SimpleNamespace(path=source, filename=source.name, metadata={"shutter":.1})
    assert np.max(abs(linear_rgb(source)-a)) < .00003
    assert linear_rgb(source, True)[8,0,0] > .5
    target = render([p], "Develop", tmp_path/"precise.tif", context=context)
    out = cv2.imread(str(target), cv2.IMREAD_UNCHANGED)
    assert out.dtype == np.uint16 and len(np.unique(out)) == 4096
    with pytest.raises(FileExistsError):
        render([p], "Develop", source)
    with pytest.raises(ValueError):
        render([p], "Develop", tmp_path/"out.jpg")
    for ext in (".hdr", ".png"):
        path = render([p,p], "HDR merge", tmp_path/("tone"+ext), times=[.1,1.], align=False)
        assert path.stat().st_size > 0
    scene = .15 + 4*a
    merged = compose([np.clip(scene*t,0,1) for t in (.1, .4, 1)], "HDR merge", [.1, .4, 1], False)
    assert np.max(abs(merged-scene)) < 1e-5
    with pytest.raises(ValueError):
        compose([a,a], "HDR merge", [1,1], False)
    with pytest.raises(ValueError):
        compose([a], "Focus stack")
    with pytest.raises(ValueError):
        compose([a,a[::2]], "Focus stack")


def test_alignment_and_focus(rng):
    a = cv2.GaussianBlur(rng.random((300,400,3),dtype="f"),(5,5),.8)
    moved = np.roll(a, (7,-13), axis=(0,1))
    b, valid = register(a, moved)
    assert valid.mean() > .91
    assert abs(a-b)[valid].mean() < .012
    assert np.allclose(b, compose([a,moved], "Register"), atol=.015)
    soft = cv2.GaussianBlur(a,(15,15),3)
    left, right = soft.copy(), soft.copy()
    left[:,:200], right[:,200:] = a[:,:200], a[:,200:]
    merged = compose([left,right], "Focus stack", align=False)
    assert np.mean(abs(merged-a)) < .05*np.mean(abs(soft-a))
    with pytest.raises(ValueError):
        register(a,a*0)
    with pytest.raises(ValueError):
        register(a,a[::2])
    with pytest.raises(ValueError):
        register(a,rng.random(a.shape,dtype="f"))


def test_scope_locations():
    a = np.zeros((100,256,3), np.uint8)
    a[...,0] = 255
    parade, vector = scopes(a)
    assert parade[0,0,0] and parade[255,257,1]
    y,x = np.unravel_index(vector.argmax(),vector.shape)
    assert y==0 and 95 < x < 103


def test_fake_camera_cli(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(ValueError):
        capture(tmp_path)
    monkeypatch.setattr("shutil.which", lambda _: "gphoto2")
    def run(args, cwd, **kw):
        assert "--keep" in args and "--capture-image-and-download" in args
        (cwd/"shot.NEF").write_bytes(b"test")
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr("subprocess.run", run)
    a, b = capture(tmp_path), capture(tmp_path)
    assert a[0].exists() and a!=b


def test_stable_poll_and_disappearance(tmp_path, repository, photo_file, context):
    monitor = FolderMonitor(tmp_path)
    assert monitor.poll(repository,context) is None
    assert monitor.poll(repository,context)["imported"] == 1
    assert monitor.poll(repository,context) is None
    photo_file.unlink()
    assert monitor.poll(repository,context) is None
    assert monitor.poll(repository,context)["missing"] == 1


def test_repeated_levels_and_fit():
    result = summarize([dict(x=x, y=x*x+2*x+3+e) for x in range(6) for e in (-1,0,1)],"x","y","Quadratic")
    assert result["groups"][2]["sd"] == 1
    assert result["groups"][2]["sem"] == pytest.approx(1/np.sqrt(3))
    assert result["metrics"]["Coefficient x^2"] == pytest.approx(1)
    assert result["metrics"]["R²"] == pytest.approx(1)
    flagged = summarize([dict(x=1,y=y) for y in (1,2,2,3,50)],"x","y","Linear")
    assert flagged["metrics"]["Flagged · retained"] == 1
    assert flagged["groups"][0]["mean"] == pytest.approx(11.6)


def test_sessions_and_report_integrity(repository, context, photo_file, tmp_path):
    params = dict(x="ISO",y="Mean luminance",fit="None",linear=False,roi=[0,.1,1,.95])
    result = measure("Experiments",[dict(path=str(photo_file))],params,context)
    assert result["result"]["groups"][0]["x"]==400
    key = repository.save_measurement(result, "Test", "Notes")
    repository.annotate(key,"repeat","<script>evil</script>")
    assert repository.measurements("Experiments")==[(key,"repeat")]
    reopened = repository.measurement(key)
    assert measure("Experiments",reopened["inputs"],params,context)["result"]==result["result"]
    for suffix in ("html","json","csv"):
        output = export_record(reopened,tmp_path/("record."+suffix))
        data = output.read_text(encoding="utf8")
        assert str(tmp_path) not in data and result["inputs"][0]["sha256"] in data
        if suffix=="html":
            assert "<script>" not in data
        if suffix=="json":
            assert "path" not in json.loads(data)["inputs"][0]
        with pytest.raises(FileExistsError):
            export_record(reopened,output)
    with pytest.raises(ValueError):
        export_record(reopened,photo_file)
    params.update(test=OPTICS[1])
    assert "grid" in measure("Optical Lab",reopened["inputs"],params,context)["result"]
    assert response(linear_rgb(photo_file),RESPONSES[1])>0
    assert response(linear_rgb(photo_file),RESPONSES[2])>0
    assert response(linear_rgb(photo_file),RESPONSES[-1])>0
    photo_file.write_bytes(b"changed")
    with pytest.raises(ValueError,match="changed"):
        measure("Experiments",reopened["inputs"],params,context)

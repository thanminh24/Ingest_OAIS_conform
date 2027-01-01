"""The archive's file list and structure map must point at the same files."""

import re
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from aip_pipeline import extract_if_needed, write_simple_mets

SAMPLE = Path(__file__).parents[1] / "samples" / "sip_out_A06.32-001-06-0002"
METS = "{http://www.loc.gov/METS/}"
XML_NAME = re.compile(r"[A-Za-z_][\w.-]*")


@pytest.fixture
def package(tmp_path):
    """Copy the sample, with its schemas in both places a package keeps them."""
    target = tmp_path / "aip"
    shutil.copytree(SAMPLE, target)
    extra = target / "representations/rep1/representation_info/schemas"
    shutil.copytree(target / "schemas", extra)
    write_simple_mets(target, "case-1")
    return target


@pytest.mark.parametrize("name", ["aip_mets.xml", "representations/rep1/mets.xml"])
def test_every_link_names_one_listed_file(package, name):
    """IDs are unique, valid XML names, and all used by the structure map."""
    root = ElementTree.parse(package / name).getroot()
    ids = [item.get("ID") for item in root.iter(f"{METS}file")]
    links = [item.get("FILEID") for item in root.iter(f"{METS}fptr")]
    assert ids
    assert len(ids) == len(set(ids))
    assert links == ids
    assert all(XML_NAME.fullmatch(value) for value in ids)


def test_zip_package_is_unpacked(tmp_path):
    """A zip is accepted; another file type is refused."""
    archive = tmp_path / "sip_out_x.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("METS.xml", "<mets/>")
    assert (extract_if_needed(archive, tmp_path / "work") / "METS.xml").is_file()
    other = tmp_path / "sip_out_x.7z"
    other.write_bytes(b"7z")
    with pytest.raises(ValueError):
        extract_if_needed(other, tmp_path / "work")

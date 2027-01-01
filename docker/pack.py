"""Write a minimal single-layer docker load archive, using Zopfli for the layer."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

USER = 65534


def encode(data):
    return json.dumps(data, separators=(",", ":")).encode()


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def compress(data):
    return gzip.compress(data, compresslevel=9, mtime=0)


def tar(files):
    # USTAR ends with two zero blocks. Avoid tarfile's extra 10 KiB padding.
    out = bytearray()
    for name, data in files.items():
        header = tarfile.TarInfo(name)
        header.size = len(data)
        header.mode = 0o644
        out.extend(header.tobuf(tarfile.USTAR_FORMAT))
        out.extend(data)
        out.extend(bytes(-len(data) % 512))
    out.extend(bytes(1024))
    return bytes(out)


def compact_header(name, mode, owner=0, size=0, kind=0):
    # V7 tar header. Unused fields stay zero.
    header = bytearray(512)
    header[:len(name)] = name
    header[100:107] = b"%07o" % mode
    header[108:115] = header[116:123] = b"%07o" % owner
    header[124:135] = b"%011o" % size
    header[156] = kind
    header[148:156] = b" " * 8
    header[148:156] = b"%07o\0" % sum(header)
    return bytes(header)


def compact_layer(binary):
    # A new volume mounted on /data takes its owner from this directory.
    return (compact_header(b"data/", 0o700, owner=USER, kind=ord("5"))
            + compact_header(b"movkv", 0o555, size=len(binary))
            + binary + bytes(-len(binary) % 512 + 1024))


def distribution_manifest(config, layer):
    # docker load reconstructs this schema 2 manifest from the archive.
    def descriptor(kind, data):
        return {"mediaType": "application/vnd.docker." + kind,
                "digest": digest(data), "size": len(data)}

    return encode({
        "schemaVersion": 2,
        "mediaType": "application/vnd.docker.distribution.manifest.v2+json",
        "config": descriptor("container.image.v1+json", config),
        "layers": [descriptor("image.rootfs.diff.tar.gzip", layer)],
    })


def build(arch, binary, dest):
    raw = compact_layer(binary)
    # Spend more time compressing the layer at build time. Docker still
    # sees ordinary gzip data and the uncompressed layer digest is unchanged.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "layer.tar"
        path.write_bytes(raw)
        layer = subprocess.check_output(["zopfli", "--gzip", "-c", str(path)])
    config = encode({
        "architecture": arch, "os": "linux",
        "config": {"User": str(USER), "Cmd": ["/movkv"]},
        "rootfs": {"type": "layers", "diff_ids": [digest(raw)]},
    })
    # The archive has a short file list instead of the distribution manifest.
    archive = compress(tar({
        "config.json": config,
        "layer.tar.gz": layer,
        "manifest.json": encode([{
            "Config": "config.json", "RepoTags": ["movkv:" + arch],
            "Layers": ["layer.tar.gz"],
        }]),
    }))
    manifest = distribution_manifest(config, layer)
    size = len(config) + len(layer) + len(manifest)
    print(f"{arch}: ELF {len(binary)} B, docker load archive {len(archive)} B")
    print(f"  Docker v2: {len(layer)} layer + {len(config)} config + "
          f"{len(manifest)} manifest = {size} B")
    if max(size, len(archive)) > 15_000:
        raise SystemExit("Image exceeds the 15,000 byte budget")
    dest.write_bytes(archive)
    sizes = {
        "arch": arch,
        "elf_bytes": len(binary),
        "archive_bytes": len(archive),
        "layer_bytes": len(layer),
        "config_bytes": len(config),
        "manifest_bytes": len(manifest),
        "image_bytes": size,
    }
    dest.with_name("size.json").write_text(json.dumps(sizes, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=("arm64", "amd64"))
    parser.add_argument("binary", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    build(args.arch, args.binary.read_bytes(), args.dest)

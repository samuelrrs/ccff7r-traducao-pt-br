"""Instala ou remove a tradução PT-BR de Crisis Core Reunion (PS5)."""

import hashlib
import json
import os
import shutil
import struct
import sys
import zlib

MAGIC = b"CCFF7RPTBR\x00\x01"
PATCH_NAME = "CCFF7R_PS5_PTBR.patch"
TITLE = "Tradução PT-BR - Crisis Core: Final Fantasy VII Reunion (PS5)"
ENTRY_HEADER = 53
CHUNK = 0x8000
DISC_FILES = ("discimg_asia.pkg", "discimg_jefigs.pkg")
SYS_FILES = ("system_asia.bin", "system_jefigs.bin")
PAK1_NAME = "pakchunk1-ps5.pak"
PAK2_NAME = "pakchunk2-ps5.pak"
MOUNT = "../../../CCFF7R/Content/PSP/Discimg/"
BACKUP_DIR = ".ptbr-backup"


def sha1_file(path):
    digest = hashlib.sha1()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(8 * 1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def fnv64(data, seed):
    hash_ = (0xCBF29CE484222325 + seed) & 0xFFFFFFFFFFFFFFFF
    for byte in data:
        hash_ ^= byte
        hash_ = (hash_ * 0x00000100000001B3) & 0xFFFFFFFFFFFFFFFF
    return hash_


def path_hash(path, seed):
    return fnv64(path.lower().encode("utf-16le"), seed)


def fstring(text):
    raw = text.encode("utf-8") + b"\x00"
    return struct.pack("<I", len(raw)) + raw


def read_fstring(buf, pos):
    length = struct.unpack_from("<i", buf, pos)[0]
    pos += 4
    if length >= 0:
        text = buf[pos : pos + length - 1].decode("utf-8")
        return text, pos + length
    length = -length
    text = buf[pos : pos + length * 2 - 2].decode("utf-16le")
    return text, pos + length * 2


def read_pkg_table(blob):
    if blob[:4] != b"FGKP":
        raise SystemExit("discimg sem magic FGKP")
    count = struct.unpack_from("<Q", blob, 8)[0]
    entries = []
    pos = 16
    for _ in range(count):
        entries.append(struct.unpack_from("<IIQ", blob, pos))
        pos += 16
    return entries


def compressed_span(reader, base, buf_size, unc_size, offset):
    reader.seek(base + offset)
    chunks = (unc_size + buf_size - 1) // buf_size
    sizes = struct.unpack("<" + "I" * chunks, reader.read(4 * chunks))
    total = 4 * chunks + sum(sizes)
    reader.seek(base + offset)
    return reader.read(total)


def compress_chunks(data, chunk=CHUNK):
    sizes = []
    blobs = []
    for start in range(0, len(data), chunk):
        compressed = zlib.compress(data[start : start + chunk], 2)
        sizes.append(len(compressed))
        blobs.append(compressed)
    return struct.pack("<" + "I" * len(sizes), *sizes) + b"".join(blobs)


def build_index(mount, seed, records, index_offset):
    encoded = bytearray()
    encoded_at = {}
    for name, entry_offset, size in records:
        encoded_at[name] = len(encoded)
        encoded += struct.pack("<III", 0xE0000000, entry_offset, size)

    phi = bytearray()
    phi += struct.pack("<I", len(records))
    for name, _offset, _size in records:
        phi += struct.pack("<QI", path_hash(name, seed), encoded_at[name])
    phi += struct.pack("<I", 0)

    fdi = bytearray()
    fdi += struct.pack("<I", 1)
    fdi += fstring("/")
    fdi += struct.pack("<I", len(records))
    for name, _offset, _size in records:
        fdi += fstring(name)
        fdi += struct.pack("<I", encoded_at[name])

    primary_len = (
        4
        + len(mount.encode("utf-8"))
        + 1
        + 4
        + 8
        + 4
        + 8
        + 8
        + 20
        + 4
        + 8
        + 8
        + 20
        + 4
        + len(encoded)
        + 4
    )
    phi_offset = index_offset + primary_len
    fdi_offset = phi_offset + len(phi)
    primary = bytearray()
    primary += fstring(mount)
    primary += struct.pack("<IQ", len(records), seed)
    primary += struct.pack("<IQQ", 1, phi_offset, len(phi))
    primary += hashlib.sha1(phi).digest()
    primary += struct.pack("<IQQ", 1, fdi_offset, len(fdi))
    primary += hashlib.sha1(fdi).digest()
    primary += struct.pack("<I", len(encoded))
    primary += encoded
    primary += struct.pack("<I", 0)
    if len(primary) != primary_len:
        raise SystemExit(f"tamanho do índice {len(primary)} != {primary_len}")
    return bytes(primary), bytes(phi), bytes(fdi)


def footer(index_offset, primary):
    out = bytearray(17)
    info = bytearray(204)
    struct.pack_into("<I", info, 0, 0x5A6F12E1)
    struct.pack_into("<IQQ", info, 4, 11, index_offset, len(primary))
    info[24:44] = hashlib.sha1(primary).digest()
    out += info
    return bytes(out)


def read_pak_tail(path):
    size = os.path.getsize(path)
    with open(path, "rb") as handle:
        handle.seek(size - 204)
        info = handle.read(204)
        _version, index_offset, index_size = struct.unpack_from("<IQQ", info, 4)
        handle.seek(index_offset)
        primary = handle.read(index_size)
    pos = 0
    mount, pos = read_fstring(primary, pos)
    count = struct.unpack_from("<I", primary, pos)[0]
    pos += 4
    seed = struct.unpack_from("<Q", primary, pos)[0]
    pos += 8
    pos += 4
    phi_offset, phi_size = struct.unpack_from("<QQ", primary, pos)
    pos += 16 + 20
    pos += 4
    fdi_offset, fdi_size = struct.unpack_from("<QQ", primary, pos)
    with open(path, "rb") as handle:
        handle.seek(phi_offset)
        phi = handle.read(phi_size)
        handle.seek(fdi_offset)
        fdi = handle.read(fdi_size)
    return {
        "mount": mount,
        "count": count,
        "seed": seed,
        "primary": primary,
        "phi": phi,
        "fdi": fdi,
    }


def pak_files(info):
    primary = info["primary"]
    pos = 0
    _mount, pos = read_fstring(primary, pos)
    pos += 4 + 8 + 4 + 16 + 20 + 4 + 16 + 20
    size = struct.unpack_from("<I", primary, pos)[0]
    pos += 4
    encoded = primary[pos : pos + size]
    fdi = info["fdi"]
    fpos = 0
    directories = struct.unpack_from("<I", fdi, fpos)[0]
    fpos += 4
    files = {}
    for _directory in range(directories):
        _dirname, fpos = read_fstring(fdi, fpos)
        nfiles = struct.unpack_from("<I", fdi, fpos)[0]
        fpos += 4
        for _file in range(nfiles):
            name, fpos = read_fstring(fdi, fpos)
            enc_at = struct.unpack_from("<I", fdi, fpos)[0]
            fpos += 4
            _flags, offset, fsize = struct.unpack_from("<III", encoded, enc_at)
            files[name.lstrip("/")] = (offset, fsize)
    return files


def parse_system(data):
    count = struct.unpack_from("<I", data, 0)[0]
    entries = []
    pos = 4
    for _ in range(count):
        entries.append(struct.unpack_from("<II", data, pos))
        pos += 8
    unknown = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    return entries, unknown, pos


def assemble_system(original, replacements):
    entries, unknown, blob = parse_system(original)
    parts = []
    for index, (rel, size) in enumerate(entries):
        if index in replacements:
            parts.append(replacements[index])
        else:
            parts.append(original[blob + rel : blob + rel + size])
    out = bytearray()
    out += struct.pack("<I", len(parts))
    packed_blob = bytearray()
    packed = []
    for part in parts:
        if len(packed_blob) % 64:
            packed_blob += b"\x00" * (64 - len(packed_blob) % 64)
        packed.append((len(packed_blob), len(part)))
        packed_blob += part
    if len(packed_blob) % 64:
        packed_blob += b"\x00" * (64 - len(packed_blob) % 64)
    for rel, size in packed:
        out += struct.pack("<II", rel, size)
    out += struct.pack("<I", unknown)
    out += packed_blob
    return bytes(out)


def assemble_pkg(pak_path, payload_at, replacements):
    with open(pak_path, "rb") as handle:
        handle.seek(payload_at)
        header = handle.read(16)
        count = struct.unpack_from("<Q", header, 8)[0]
        table = read_pkg_table(header + handle.read(count * 16))
        out = bytearray()
        out += b"FGKP"
        out += struct.pack("<IQ", 16, len(table))
        table_pos = len(out)
        out += b"\x00" * (16 * len(table))
        total = len(table)
        for index, entry in enumerate(table):
            if entry[0] == 0:
                packed = (0, 0, 0)
            elif index in replacements:
                data = replacements[index]
                offset = len(out)
                out += compress_chunks(data)
                packed = (CHUNK, len(data), offset)
            else:
                offset = len(out)
                out += compressed_span(handle, payload_at, *entry)
                packed = (entry[0], entry[1], offset)
            struct.pack_into("<IIQ", out, table_pos + index * 16, *packed)
            if index and index % 1000 == 0:
                print(f"\r  discimg: {index * 100 // total:3d}%", end="", flush=True)
        print(f"\r  discimg: 100%")
    return bytes(out)


def write_pak(path, mount, seed, files):
    files = sorted(files, key=lambda item: item[0])
    records = []
    with open(path, "wb") as out:
        for name, data in files:
            entry_offset = out.tell()
            digest = hashlib.sha1(data).digest()
            header = struct.pack("<QQQI", 0, len(data), len(data), 0)
            header += digest + struct.pack("<BI", 0, 0)
            if len(header) != ENTRY_HEADER:
                raise SystemExit("cabeçalho de pak inesperado")
            out.write(header)
            out.write(data)
            records.append((name, entry_offset, len(data)))
        index_offset = out.tell()
        primary, phi, fdi = build_index(mount, seed, records, index_offset)
        out.write(primary)
        out.write(phi)
        out.write(fdi)
        out.write(footer(index_offset, primary))


def payload_sha1(disc, system):
    digest = hashlib.sha1()
    for index in sorted(disc):
        digest.update(struct.pack("<I", index))
        digest.update(disc[index])
    for index in sorted(system):
        digest.update(struct.pack("<I", index))
        digest.update(system[index])
    return digest.hexdigest()


def read_blobs(handle):
    count = struct.unpack("<I", handle.read(4))[0]
    found = {}
    for _item in range(count):
        index, raw_len, comp_len = struct.unpack("<III", handle.read(12))
        raw = zlib.decompress(handle.read(comp_len))
        if len(raw) != raw_len:
            raise SystemExit("arquivo de patch corrompido")
        found[index] = raw
    return found


def load_patch(path):
    with open(path, "rb") as handle:
        if handle.read(len(MAGIC)) != MAGIC:
            raise SystemExit("arquivo de patch inválido")
        size = struct.unpack("<I", handle.read(4))[0]
        meta = json.loads(handle.read(size))
        disc = read_blobs(handle)
        system = read_blobs(handle)
        if handle.read(1):
            raise SystemExit("arquivo de patch corrompido")
    if payload_sha1(disc, system) != meta["payload_sha1"]:
        raise SystemExit("arquivo de patch corrompido")
    if len(disc) != 748 or len(system) != 18:
        raise SystemExit("arquivo de patch incompleto")
    return meta, disc, system


def save_patch(path, meta, disc, system):
    meta = dict(meta)
    meta["payload_sha1"] = payload_sha1(disc, system)
    header = json.dumps(meta, ensure_ascii=False).encode("utf-8")
    with open(path, "wb") as handle:
        handle.write(MAGIC)
        handle.write(struct.pack("<I", len(header)))
        handle.write(header)
        for group in (disc, system):
            handle.write(struct.pack("<I", len(group)))
            for index in sorted(group):
                raw = group[index]
                compressed = zlib.compress(raw, 9)
                handle.write(struct.pack("<III", index, len(raw), len(compressed)))
                handle.write(compressed)
    return meta


def base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def ask_folder():
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        return sys.argv[1]
    try:
        import tkinter
        from tkinter import filedialog

        window = tkinter.Tk()
        window.withdraw()
        window.attributes("-topmost", True)
        path = filedialog.askdirectory(
            title="Selecione a pasta do jogo (ex.: PPSA07809-app0)"
        )
        window.destroy()
        if path:
            return path
    except Exception:
        pass
    return input("Caminho da pasta do jogo (PPSA07809-app0): ")


def find_app(folder):
    folder = os.path.abspath(folder.strip().strip('"'))
    checked = []

    def consider(path):
        pak = os.path.join(path, "ccff7r", "content", "paks", PAK1_NAME)
        index = os.path.join(path, "ampr_emu.index")
        if os.path.isfile(pak) and os.path.isfile(index):
            return path
        return None

    for cand in (folder, os.path.join(folder, "PPSA07809-app0")):
        found = consider(cand)
        if found:
            return found
        checked.append(cand)
    for root, dirs, files in os.walk(folder):
        if root.count(os.sep) - folder.count(os.sep) >= 4:
            dirs[:] = []
        if PAK1_NAME in files:
            app = os.path.dirname(os.path.dirname(os.path.dirname(root)))
            found = consider(app)
            if found:
                return found
    return None


def paks_dir(app):
    return os.path.join(app, "ccff7r", "content", "paks")


def backup_dir(app):
    return os.path.join(paks_dir(app), BACKUP_DIR)


def read_sizes(app):
    path = os.path.join(app, "ampr_emu.index")
    data = open(path, "rb").read()
    strings = data.find(b"/app0/")
    if strings < 56:
        raise SystemExit("índice AMPR inválido")
    records = (strings - 56) // 24
    names = data[strings:].split(b"\x00")
    found = {}
    for record, name in enumerate(names[:records]):
        if name.endswith(b"/" + PAK1_NAME.encode()) or name.endswith(b"/" + PAK2_NAME.encode()):
            found[os.path.basename(name.decode())] = struct.unpack_from("<Q", data, 56 + record * 24)[0]
    if set(found) != {PAK1_NAME, PAK2_NAME}:
        raise SystemExit("não achei os dois paks no índice AMPR")
    return found


def write_sizes(app, sizes):
    path = os.path.join(app, "ampr_emu.index")
    data = bytearray(open(path, "rb").read())
    strings = data.find(b"/app0/")
    records = (strings - 56) // 24
    names = bytes(data[strings:]).split(b"\x00")
    seen = 0
    for record, name in enumerate(names[:records]):
        base = os.path.basename(name.decode()) if name else ""
        if base not in sizes:
            continue
        struct.pack_into("<Q", data, 56 + record * 24, sizes[base])
        seen += 1
    if seen != len(sizes):
        raise SystemExit("não achei os dois paks no índice AMPR")
    open(path, "wb").write(data)


def classify(app, meta):
    pak1 = os.path.join(paks_dir(app), PAK1_NAME)
    pak2 = os.path.join(paks_dir(app), PAK2_NAME)
    if not (os.path.isfile(pak1) and os.path.isfile(pak2)):
        return "ausente", None
    digest1 = sha1_file(pak1)
    digest2 = sha1_file(pak2)
    pair = (digest1, digest2)
    if pair == (meta["orig_pak1_sha1"], meta["orig_pak2_sha1"]):
        return "original", pair
    if pair == (meta["new_pak1_sha1"], meta["new_pak2_sha1"]):
        return "traduzido", pair
    return "diferente", pair


def original_copies(app, meta):
    """Pastas que podem ter os paks originais, se o hash conferir."""
    candidates = [
        backup_dir(app),
        os.path.join(os.path.dirname(app), "backup-original"),
    ]
    good = []
    for folder in candidates:
        pak1 = os.path.join(folder, PAK1_NAME)
        pak2 = os.path.join(folder, PAK2_NAME)
        if not (os.path.isfile(pak1) and os.path.isfile(pak2)):
            continue
        if sha1_file(pak1) == meta["orig_pak1_sha1"] and sha1_file(pak2) == meta["orig_pak2_sha1"]:
            good.append(folder)
    return good


def build_translated(orig_pak1, orig_pak2, disc, system, dest_dir):
    info1 = read_pak_tail(orig_pak1)
    info2 = read_pak_tail(orig_pak2)
    if info1["mount"] != MOUNT or info2["mount"] != MOUNT:
        raise SystemExit("mount dos paks não é o desta versão do jogo")
    files1 = pak_files(info1)
    files2 = pak_files(info2)
    if files1.get("discimg_asia.pkg", (None,))[0] != 0:
        raise SystemExit("discimg_asia.pkg não está no começo do pak")
    if files2.get("system_asia.bin", (None,))[0] != 0:
        raise SystemExit("system_asia.bin não está no começo do pak")
    print("Montando o texto...")
    pkg = assemble_pkg(orig_pak1, ENTRY_HEADER, disc)
    with open(orig_pak2, "rb") as handle:
        handle.seek(ENTRY_HEADER)
        original_system = handle.read(files2["system_asia.bin"][1])
    entries, _unknown, _blob = parse_system(original_system)
    if max(system) >= len(entries):
        raise SystemExit("system.bin com quantidade de arquivos inesperada")
    rebuilt = assemble_system(original_system, system)
    os.makedirs(dest_dir, exist_ok=True)
    out1 = os.path.join(dest_dir, PAK1_NAME)
    out2 = os.path.join(dest_dir, PAK2_NAME)
    print("Gravando pakchunk1...")
    write_pak(out1, info1["mount"], info1["seed"], [(name, pkg) for name in DISC_FILES])
    print("Gravando pakchunk2...")
    write_pak(out2, info2["mount"], info2["seed"], [(name, rebuilt) for name in SYS_FILES])
    return out1, out2


def install(app, meta, disc, system):
    state, _pair = classify(app, meta)
    sources = original_copies(app, meta)
    if state == "traduzido":
        print("A tradução já está instalada.")
        return 0
    if state == "ausente":
        print("Não encontrei os dois paks.")
        return 1
    if state == "diferente" and not sources:
        print("Estes paks não são o original desta versão nem a tradução.")
        print("Nada foi alterado.")
        return 1
    if state != "original":
        print("Continuando uma instalação interrompida a partir do backup.")

    folder = backup_dir(app)
    print("Copiando os paks originais para o backup...")
    os.makedirs(folder, exist_ok=True)
    sizes = read_sizes(app)
    donor = paks_dir(app) if state == "original" else sources[0]
    for name in (PAK1_NAME, PAK2_NAME):
        target = os.path.join(folder, name)
        if not os.path.isfile(target) or sha1_file(target) != meta["orig_" + ("pak1_sha1" if name == PAK1_NAME else "pak2_sha1")]:
            shutil.copy2(os.path.join(donor, name), target)
    with open(os.path.join(folder, "tamanhos.json"), "w", encoding="utf-8") as handle:
        json.dump(sizes, handle)
    if sha1_file(os.path.join(folder, PAK1_NAME)) != meta["orig_pak1_sha1"]:
        raise SystemExit("a cópia de backup não confere")
    source = folder

    temp = os.path.join(paks_dir(app), ".ptbr-tmp")
    if os.path.isdir(temp):
        shutil.rmtree(temp)
    try:
        out1, out2 = build_translated(
            os.path.join(source, PAK1_NAME),
            os.path.join(source, PAK2_NAME),
            disc,
            system,
            temp,
        )
        if sha1_file(out1) != meta["new_pak1_sha1"] or sha1_file(out2) != meta["new_pak2_sha1"]:
            raise SystemExit("o pak gerado não confere com a tradução")
        os.replace(out1, os.path.join(paks_dir(app), PAK1_NAME))
        os.replace(out2, os.path.join(paks_dir(app), PAK2_NAME))
        write_sizes(
            app,
            {
                PAK1_NAME: os.path.getsize(os.path.join(paks_dir(app), PAK1_NAME)),
                PAK2_NAME: os.path.getsize(os.path.join(paks_dir(app), PAK2_NAME)),
            },
        )
    except BaseException:
        live1 = os.path.join(paks_dir(app), PAK1_NAME)
        if os.path.isfile(os.path.join(folder, PAK1_NAME)) and sha1_file(live1) != meta["orig_pak1_sha1"]:
            for name in (PAK1_NAME, PAK2_NAME):
                saved = os.path.join(folder, name)
                if os.path.isfile(saved):
                    shutil.copy2(saved, os.path.join(paks_dir(app), name))
            sizes_path = os.path.join(folder, "tamanhos.json")
            if os.path.isfile(sizes_path):
                write_sizes(app, json.load(open(sizes_path, encoding="utf-8")))
        raise
    finally:
        if os.path.isdir(temp):
            shutil.rmtree(temp, ignore_errors=True)
    print("Tradução instalada.")
    print("Para remover, execute o instalador de novo na mesma pasta.")
    return 0


def remove(app, meta):
    state, _pair = classify(app, meta)
    sources = original_copies(app, meta)
    if state == "original" and not sources:
        print("A tradução não está instalada. Nada foi alterado.")
        return 0
    if not sources:
        print("A tradução está instalada, mas não achei os paks originais para restaurar.")
        print("Nada foi alterado.")
        return 1
    source = sources[0]
    print("Restaurando os paks originais...")
    for name in (PAK1_NAME, PAK2_NAME):
        shutil.copy2(os.path.join(source, name), os.path.join(paks_dir(app), name))
    sizes_path = os.path.join(source, "tamanhos.json")
    if os.path.isfile(sizes_path):
        write_sizes(app, json.load(open(sizes_path, encoding="utf-8")))
    elif source == backup_dir(app):
        raise SystemExit("o backup não tem os tamanhos do índice AMPR")
    else:
        write_sizes(
            app,
            {
                PAK1_NAME: os.path.getsize(os.path.join(source, PAK1_NAME)),
                PAK2_NAME: os.path.getsize(os.path.join(source, PAK2_NAME)),
            },
        )
    folder = backup_dir(app)
    if os.path.isdir(folder) and source == folder:
        shutil.rmtree(folder)
    if classify(app, meta)[0] != "original":
        raise SystemExit("a restauração não voltou os paks ao original")
    print("Tradução removida. Os arquivos voltaram ao original.")
    return 0


def prepare_console():
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main():
    prepare_console()
    print("=" * 64)
    print(TITLE)
    print("=" * 64)
    patch_path = os.path.join(base_dir(), PATCH_NAME)
    if not os.path.isfile(patch_path):
        print(f"Não encontrei {PATCH_NAME} ao lado do instalador.")
        return 1
    folder = ask_folder()
    if not folder or not str(folder).strip():
        print("Nenhuma pasta selecionada.")
        return 1
    app = find_app(folder)
    if not app:
        print("Não encontrei pakchunk1-ps5.pak e ampr_emu.index nessa pasta.")
        return 1
    print("Pasta do jogo:", app)
    print("Verificando arquivos...")
    meta, disc, system = load_patch(patch_path)
    state, _pair = classify(app, meta)
    print(f"  {PAK1_NAME}: {state}")
    if state == "diferente" and not original_copies(app, meta):
        print("Versão de jogo diferente, ou outro mod nesses dois paks. Nada foi alterado.")
        return 1
    if state == "traduzido":
        answer = input("\nA tradução já está instalada. Deseja REMOVER? (s/N): ")
        if answer.strip().lower() != "s":
            return 0
        return remove(app, meta)
    if state == "diferente":
        if not original_copies(app, meta):
            print("Versão de jogo diferente, ou outro mod nesses dois paks. Nada foi alterado.")
            return 1
        print("A instalação anterior não terminou.")
        answer = input("Restaurar os paks originais? (S/n): ")
        if answer.strip().lower() == "n":
            return 0
        return remove(app, meta)
    answer = input("\nInstalar a tradução? (S/n): ")
    if answer.strip().lower() == "n":
        return 0
    return install(app, meta, disc, system)


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        code = 1
    except Exception as exc:
        print("\nErro:", exc)
        code = 1
    if not os.environ.get("CCFF7R_AUTO"):
        input("\nPressione Enter para sair...")
    sys.exit(code)

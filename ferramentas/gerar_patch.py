"""Gera CCFF7R_PS5_PTBR.patch a partir do dump local e da tradução de PC.

Não entra no instalador. Uso, na raiz do repositório:

    set CCFF7R_DUMP=C:\\caminho\\do\\dump
    python ferramentas\\gerar_patch.py

O dump precisa de backup-original, backup-traduzido e work\\pc_discimg.pkg
e work\\pc_system.bin. O patch só guarda os arquivos de texto que mudam.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aplicar_traducao as inst

ENTRY = inst.ENTRY_HEADER


def table_of(path, base):
    with open(path, "rb") as handle:
        handle.seek(base)
        header = handle.read(16)
        count = int.from_bytes(header[8:16], "little")
        return inst.read_pkg_table(header + handle.read(count * 16))


def pkg_file(handle, base, buf_size, unc_size, offset):
    handle.seek(base + offset)
    chunks = (unc_size + buf_size - 1) // buf_size
    sizes = inst.struct.unpack("<" + "I" * chunks, handle.read(4 * chunks))
    out = bytearray()
    for size in sizes:
        out += inst.zlib.decompress(handle.read(size))
    return bytes(out[:unc_size])


def main():
    root = os.environ.get("CCFF7R_DUMP")
    if not root:
        raise SystemExit("defina CCFF7R_DUMP com a pasta do dump")
    orig1 = os.path.join(root, "backup-original", inst.PAK1_NAME)
    orig2 = os.path.join(root, "backup-original", inst.PAK2_NAME)
    ready1 = os.path.join(root, "backup-traduzido", inst.PAK1_NAME)
    ready2 = os.path.join(root, "backup-traduzido", inst.PAK2_NAME)
    pc_pkg = os.path.join(root, "work", "pc_discimg.pkg")
    pc_sys = os.path.join(root, "work", "pc_system.bin")

    pc_table = table_of(pc_pkg, 0)
    ps_table = table_of(orig1, ENTRY)
    disc = {}
    with open(pc_pkg, "rb") as pc, open(orig1, "rb") as ps:
        for index, (pc_entry, ps_entry) in enumerate(zip(pc_table, ps_table)):
            if pc_entry[0] == 0 or ps_entry[0] == 0:
                continue
            same = pc_entry[:2] == ps_entry[:2]
            if same:
                pc_data = pkg_file(pc, 0, *pc_entry)
                ps_data = pkg_file(ps, ENTRY, *ps_entry)
                if pc_data != ps_data and pc_data[:4] == b"EPF.":
                    disc[index] = pc_data
                continue
            data = pkg_file(pc, 0, *pc_entry)
            if data[:4] == b"Atel":
                disc[index] = data
    print("discimg", len(disc))

    info2 = inst.read_pak_tail(orig2)
    sys_size = inst.pak_files(info2)["system_asia.bin"][1]
    with open(orig2, "rb") as handle:
        handle.seek(ENTRY)
        original = handle.read(sys_size)
    pc = open(pc_sys, "rb").read()
    pc_entries, pc_unknown, pc_blob = inst.parse_system(pc)
    ps_entries, ps_unknown, ps_blob = inst.parse_system(original)
    if pc_unknown != ps_unknown or len(pc_entries) != len(ps_entries):
        raise SystemExit("system.bin diferente do esperado")
    system = {}
    for index, ((pc_rel, pc_size), (ps_rel, ps_size)) in enumerate(zip(pc_entries, ps_entries)):
        pc_bytes = pc[pc_blob + pc_rel : pc_blob + pc_rel + pc_size]
        ps_bytes = original[ps_blob + ps_rel : ps_blob + ps_rel + ps_size]
        if pc_bytes != ps_bytes:
            system[index] = pc_bytes
    print("system", len(system))
    if len(disc) != 748 or len(system) != 18:
        raise SystemExit("a comparação não bate com a tradução conhecida")

    out = os.path.join(inst.base_dir(), inst.PATCH_NAME)
    meta = {
        "version": "1.0.0",
        "orig_pak1_sha1": inst.sha1_file(orig1),
        "orig_pak2_sha1": inst.sha1_file(orig2),
        "new_pak1_sha1": "",
        "new_pak2_sha1": "",
    }
    temp = os.path.join(root, "work", "patch-teste")
    if os.path.isdir(temp):
        import shutil
        shutil.rmtree(temp)
    built1, built2 = inst.build_translated(orig1, orig2, disc, system, temp)
    if open(built1, "rb").read() != open(ready1, "rb").read():
        raise SystemExit("pakchunk1 gerado difere do traduzido conhecido")
    if open(built2, "rb").read() != open(ready2, "rb").read():
        raise SystemExit("pakchunk2 gerado difere do traduzido conhecido")
    meta["new_pak1_sha1"] = inst.sha1_file(built1)
    meta["new_pak2_sha1"] = inst.sha1_file(built2)
    inst.save_patch(out, meta, disc, system)
    print("patch", out, os.path.getsize(out))
    import shutil
    shutil.rmtree(temp)


if __name__ == "__main__":
    main()

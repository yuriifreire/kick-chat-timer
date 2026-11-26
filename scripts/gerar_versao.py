# Gera o arquivo de metadados (nome do produto, versão etc.) que o PyInstaller
# grava dentro do KickChatTimer.exe.
# Uso: python scripts/gerar_versao.py 1.2.0 version_info.txt
# SPDX-License-Identifier: GPL-3.0-or-later

import re
import sys

PRODUTO = "Kick Chat Timer"
AUTOR = "Yuri Freire"
DESCRICAO = "Kick Chat Timer - mensagens automaticas no chat da Kick"


def main():
    versao, destino = sys.argv[1], sys.argv[2]
    nums = [int(n) for n in re.findall(r"\d+", versao)][:4]
    nums += [0] * (4 - len(nums))
    tupla = tuple(nums)
    texto = ".".join(map(str, tupla))
    conteudo = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={tupla}, prodvers={tupla}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041604B0', [
      StringStruct('CompanyName', '{AUTOR}'),
      StringStruct('FileDescription', '{DESCRICAO}'),
      StringStruct('FileVersion', '{texto}'),
      StringStruct('InternalName', 'KickChatTimer'),
      StringStruct('LegalCopyright', 'Copyright (C) 2026 {AUTOR} - GPL-3.0'),
      StringStruct('OriginalFilename', 'KickChatTimer.exe'),
      StringStruct('ProductName', '{PRODUTO}'),
      StringStruct('ProductVersion', '{texto}')])]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])
  ]
)
"""
    with open(destino, "w", encoding="utf-8") as f:
        f.write(conteudo)
    print(f"{PRODUTO} {texto} -> {destino}")


if __name__ == "__main__":
    main()

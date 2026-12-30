export const MAX_IMPORT_BYTES = 2 * 1024 * 1024

export interface DecodedImportFile {
  text: string
  encoding: 'utf-8' | 'gb18030'
}

/**
 * 解码导入文本字节：先按 UTF-8 严格解码，失败再按 GB18030（Excel 另存的 CSV 常见）。
 */
export function decodeImportBytes(buffer: ArrayBuffer | Uint8Array): DecodedImportFile {
  const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer)
  try {
    const utf8 = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
    // 去掉 UTF-8 BOM
    return {
      text: utf8.replace(/^\uFEFF/, ''),
      encoding: 'utf-8',
    }
  } catch {
    const gb = new TextDecoder('gb18030').decode(bytes)
    return {
      text: gb.replace(/^\uFEFF/, ''),
      encoding: 'gb18030',
    }
  }
}

export async function readImportFile(file: File): Promise<DecodedImportFile> {
  if (file.size > MAX_IMPORT_BYTES) {
    throw new Error('文件大小超过 2 MB 上限，请拆分后分批导入。')
  }
  const buffer = await file.arrayBuffer()
  return decodeImportBytes(buffer)
}

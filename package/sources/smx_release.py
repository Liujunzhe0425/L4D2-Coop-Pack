from pathlib import Path
import struct,re,zlib

def redact_debug_paths(raw):
    if raw[:4]!=b'FFPS' or raw[6]!=1:
        raise ValueError('Unrecognized SourcePawn container')
    section_count=raw[15]
    name_pos,data_pos=struct.unpack_from('<II',raw,16)
    unpacked=bytearray(raw[:data_pos]+zlib.decompress(raw[data_pos:]))
    sections={}
    for i in range(section_count):
        idx,offset,length=struct.unpack_from('<III',unpacked,24+12*i)
        name=unpacked[name_pos+idx:unpacked.index(0,name_pos+idx)].decode('ascii')
        sections[name]=(offset,length)
    names,size=sections['.names']
    files,file_size=sections['.dbg.files']
    for row in range(files,files+file_size,8):
        idx=struct.unpack_from('<I',unpacked,row+4)[0]
        if idx>=size: raise ValueError('Invalid debug string')
        start=names+idx;end=unpacked.index(0,start)
        text=bytes(unpacked[start:end])
        if b'/' in text or b'\\' in text:
            leaf=re.split(rb'[\\/]',text)[-1]
            if not re.fullmatch(rb'[\w.\-]+',leaf):raise ValueError('Unexpected debug basename')
            unpacked[start:end]=leaf.ljust(len(text),b'\0')
    if re.search(rb'[A-Za-z]:[\\/][a-zA-Z]{2}',unpacked):raise ValueError('Unexpected machine-specific path')
    compressed=zlib.compress(unpacked[data_pos:],9)
    struct.pack_into('<I',unpacked,7,data_pos+len(compressed))
    return bytes(unpacked[:data_pos])+compressed

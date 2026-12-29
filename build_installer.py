"""Build a per-user Windows installer from an already prepared portable folder.
WiX 3.14.1 compiler path is passed explicitly. Never packages local user data.
"""
import argparse,hashlib,uuid,xml.etree.ElementTree as ET,subprocess
from pathlib import Path
NS='http://schemas.microsoft.com/wix/2006/wi'
BAL='http://schemas.microsoft.com/wix/BalExtension'
ET.register_namespace('',NS);ET.register_namespace('bal',BAL)
def elem(node,name,**attrs):return ET.SubElement(node,'{'+NS+'}'+name,attrs)
def ident(prefix,rel):return prefix+hashlib.sha1(rel.casefold().encode()).hexdigest()[:26]
def guid(rel):return str(uuid.uuid5(uuid.NAMESPACE_URL,'dotvoice:component:'+rel.casefold())).upper()
def allowed(p):
    rel=p.as_posix().lower()
    parts=p.parts
    if '__pycache__' in parts or p.suffix.lower() in ('.pyc','.pyo','.whl','.log','.jsonl','.npz','.wav'):return False
    if any(n.lower() in {'config.json','app_status.json','app_settings.json','app_result.json','live_call_verified.json','show_window.request','direct_url.json'} for n in parts):return False
    if 'comtypes/gen/' in rel and p.name!='__init__.py':return False
    return True
def generate(payload,out):
    root=ET.Element('{'+NS+'}Wix')
    product=elem(root,'Product',Id='*',Name='DotVoice',Language='1033',Version='0.1.0',Manufacturer='DotVoice contributors',UpgradeCode='05A17378-6E2F-44D9-BC0B-79C2C061A67F')
    elem(product,'Package',InstallerVersion='500',Compressed='yes',InstallScope='perUser',InstallPrivileges='limited',Platform='x64')
    elem(product,'MajorUpgrade',DowngradeErrorMessage='A newer version of DotVoice is installed.')
    elem(product,'MediaTemplate',EmbedCab='yes',CompressionLevel='high')
    elem(product,'Property',Id='ARPPRODUCTICON',Value='') if False else None
    target=elem(product,'Directory',Id='TARGETDIR',Name='SourceDir')
    profile=elem(target,'Directory',Id='LocalAppDataFolder')
    programs=elem(profile,'Directory',Id='ProgramsFolder',Name='Programs')
    install=elem(programs,'Directory',Id='INSTALLFOLDER',Name='DotVoice')
    menu=elem(target,'Directory',Id='ProgramMenuFolder')
    menu=elem(menu,'Directory',Id='DotVoiceMenu',Name='DotVoice')
    feature=elem(product,'Feature',Id='Main',Title='DotVoice',Level='1')
    dirs={Path('.'):install};fileids={}
    files=[p.relative_to(payload) for p in payload.rglob('*') if p.is_file() and allowed(p.relative_to(payload))]
    for dirpath in sorted({p.parent for p in files}|{ancestor for p in files for ancestor in p.parents},key=lambda p:(len(p.parts),str(p))):
        if dirpath==Path('.'):continue
        parent=dirs[dirpath.parent]
        dirs[dirpath]=elem(parent,'Directory',Id=ident('D',dirpath.as_posix()),Name=dirpath.name)
    for path,node in dirs.items():
        local=[p for p in files if p.parent==path]
        # Each directory needs a per-user uninstall record, including parent-only directories.
        key=ident('C',path.as_posix());c=elem(node,'Component',Id=key,Guid=guid(path.as_posix()),Win64='yes')
        for f in sorted(local):
            i=ident('F',f.as_posix());fileids[f.as_posix()]=i
            elem(c,'File',Id=i,Source=str(payload/f),Name=f.name)
        elem(c,'RegistryValue',Root='HKCU',Key='Software\\DotVoice\\InstallerComponents',Name=key,Type='integer',Value='1',KeyPath='yes')
        elem(c,'RemoveFolder',Id=ident('R',path.as_posix()),On='uninstall')
        if path==Path('.'):elem(c,'RemoveFolder',Id='RemoveProgramsIfEmpty',Directory='ProgramsFolder',On='uninstall')
        elem(feature,'ComponentRef',Id=key)
    c=elem(menu,'Component',Id='MenuShortcut',Guid='34BE9E8A-366B-4342-9A2D-C582BA9272D8',Win64='yes')
    elem(c,'Shortcut',Id='StartMenuShortcut',Name='DotVoice',Target='[#'+fileids['DotVoice.exe']+']',WorkingDirectory='INSTALLFOLDER')
    elem(c,'RegistryValue',Root='HKCU',Key='Software\\DotVoice\\InstallerComponents',Name='Shortcut',Type='integer',Value='1',KeyPath='yes')
    elem(c,'RemoveFolder',Id='RemoveMenu',On='uninstall')
    elem(feature,'ComponentRef',Id='MenuShortcut')
    ET.ElementTree(root).write(out/'package.wxs',encoding='utf-8',xml_declaration=True)
    return len(files)
def main():
    parser=argparse.ArgumentParser();parser.add_argument('payload',type=Path);parser.add_argument('wix',type=Path);parser.add_argument('out',type=Path);a=parser.parse_args()
    p=a.payload.resolve();w=a.wix.resolve();o=a.out.resolve();o.mkdir(parents=True,exist_ok=True)
    print('INSTALLER_FILES',generate(p,o),flush=True)
    subprocess.run([str(w/'candle.exe'),'-nologo','-arch','x64','-out',str(o/'package.wixobj'),str(o/'package.wxs')],check=True)
    msi=o/'DotVoice-0.1.0-beta.1-x64.msi'
    subprocess.run([str(w/'light.exe'),'-nologo','-cultures:en-us','-out',str(msi),str(o/'package.wixobj')],check=True)
    print('MSI_READY',msi.stat().st_size,flush=True)
    root=ET.Element('{'+NS+'}Wix')
    bundle=elem(root,'Bundle',Name='DotVoice Setup',Version='0.1.0.0',Manufacturer='DotVoice contributors',UpgradeCode='D96856CB-2ABD-43D1-9CE2-B4B33B8957A3',DisableModify='yes')
    ba=elem(bundle,'BootstrapperApplicationRef',Id='WixStandardBootstrapperApplication.HyperlinkLicense')
    ET.SubElement(ba,'{'+BAL+'}WixStandardBootstrapperApplication',{'LicenseUrl':'','SuppressOptionsUI':'yes'})
    chain=elem(bundle,'Chain')
    elem(chain,'MsiPackage',SourceFile=str(msi),Compressed='yes',DisplayInternalUI='no')
    ET.ElementTree(root).write(o/'bundle.wxs',encoding='utf-8',xml_declaration=True)
    ext=str(w/'WixBalExtension.dll')
    subprocess.run([str(w/'candle.exe'),'-nologo','-ext',ext,'-out',str(o/'bundle.wixobj'),str(o/'bundle.wxs')],check=True)
    exe=o/'DotVoice-Setup-0.1.0-beta.1-x64.exe'
    subprocess.run([str(w/'light.exe'),'-nologo','-ext',ext,'-out',str(exe),str(o/'bundle.wixobj')],check=True)
    print('SETUP_READY',exe.stat().st_size,flush=True)
if __name__=='__main__':main()

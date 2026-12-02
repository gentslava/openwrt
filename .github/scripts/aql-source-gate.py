#!/usr/bin/env python3
"""Read-only gates for the separate official AQL compile workflow.
No firmware packaging, router access, SDK, or external-kernel substitution.
"""
from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,sys
ROOT=Path.cwd()
ART=ROOT/'artifacts'
ART.mkdir(exist_ok=True)
PATCH='package/kernel/mac80211/patches/ath12k/115-wifi-ath12k-integrate-airtime-queue-limits.patch'
MANIFEST=ROOT/'.github/aql-prepared-hashes.json'

def run(*args):
    return subprocess.check_output(args,text=True).strip()

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save(name,obj):
    (ART/name).write_text(json.dumps(obj,indent=2)+'\n')

def prepared():
    candidates=list((ROOT/'build_dir').glob('target-*/linux-qualcommbe_ipq95xx/mac80211-regular/backports-7.2'))
    assert len(candidates)==1, candidates
    src=candidates[0]
    expected=json.loads(MANIFEST.read_text())['files']
    observed={f:digest(src/f) for f in expected}
    save('prepared-hashes.json',{'directory':str(src.relative_to(ROOT)),'files':observed})
    assert observed==expected, 'Prepared source differs from the reviewed official stack'
    return src

def provenance():
    base=os.environ['SOURCE_BASE'];head=os.environ['SOURCE_HEAD']
    assert re.fullmatch('[0-9a-f]{40}',base) and re.fullmatch('[0-9a-f]{40}',head)
    assert run('git','rev-parse','HEAD^')==head, 'CI commit must directly follow the source commit'
    assert run('git','rev-parse',head+'^')==base, 'Source commit must directly follow the pinned official base'
    source_files=run('git','diff','--name-only',base,head).splitlines()
    assert set(source_files)=={PATCH,'package/kernel/mac80211/Makefile'},source_files
    ci_allowed={'.github/workflows/official-aql-kbuild.yml','.github/aql-prepared-hashes.json','.github/scripts/aql-source-gate.py'}
    ci_allowed.update('.github/workflows/'+f+'.yml' for f in ['kernel','packages','push-containers','toolchain','tools'])
    ci_files=run('git','diff','--name-only',head,'HEAD').splitlines()
    assert set(ci_files)==ci_allowed,ci_files
    expected=os.environ['AQL_PATCH_SHA256']
    assert digest(ROOT/PATCH)==expected
    prior=subprocess.check_output(['git','show',head+':'+PATCH])
    assert hashlib.sha256(prior).hexdigest()==expected
    assert run('git','diff',head,'HEAD','--','package')=='', 'CI branch changes package source'
    save('provenance.json',{'source_base':base,'source_head':head,'ci_head':run('git','rev-parse','HEAD'),'source_files':source_files,'ci_files':ci_files,'patch_sha256':expected,'kbuild':'not yet run'})

def config():
    lines=set((ROOT/'.config').read_text().splitlines())
    required=['TARGET_qualcommbe','TARGET_qualcommbe_ipq95xx','TARGET_qualcommbe_ipq95xx_DEVICE_8devices_kiwi-dvk','PACKAGE_kmod-ath12k','PACKAGE_kmod-mac80211','PACKAGE_kmod-cfg80211','PACKAGE_MAC80211_DEBUGFS','PACKAGE_MAC80211_TRACING','PACKAGE_MAC80211_MESH','ATH12K_THERMAL']
    missing=[f'CONFIG_{x}=y' for x in required if f'CONFIG_{x}=y' not in lines]
    assert not missing,missing
    assert not any(x.split('=',1)[0] in ['CONFIG_EXTERNAL_KERNEL_TREE','CONFIG_KERNEL_GIT_CLONE_URI'] and x.split('=',1)[-1] not in ['\"\"',''] for x in lines)
    need='CONFIG_NEED_BPF_TOOLCHAIN=y' in lines
    llvm_build='CONFIG_USE_LLVM_BUILD=y' in lines
    llvm_prebuilt='CONFIG_USE_LLVM_PREBUILT=y' in lines
    assert 'CONFIG_BUILD_ALL_HOST_TOOLS=y' not in lines and 'CONFIG_KERNEL_RUST=y' not in lines
    if not need:
        assert not llvm_build and not llvm_prebuilt, 'Unexpected LLVM use without a BPF dependency'
        save('llvm-bpf.json',{'needed':False,'mode':'not selected','evidence':'Resolved NEED_BPF_TOOLCHAIN, USE_LLVM_BUILD, USE_LLVM_PREBUILT, KERNEL_RUST, BUILD_ALL_HOST_TOOLS are not enabled; tools/Makefile:88 therefore omits llvm-bpf'})
    else:
        assert llvm_build != llvm_prebuilt, 'Need exactly one resolved BPF toolchain'
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('need_bpf='+str(need).lower()+'\n')
    save('config-check.json',{'profile':'8devices_kiwi-dvk','target':'qualcommbe/ipq95xx','required_y':required,'source_matched_toolchain_and_kernel':True})


def llvm():
    # Retain the previously verified 139 prebuilt identity. A republished tar
    # with the same name cannot be silently accepted.
    filename=os.environ['LLVM_BPF_FILENAME'];expected=os.environ['LLVM_BPF_SHA256']
    assert filename=='llvm-bpf-22.1.3.Linux-x86_64.tar.zst'
    assert expected=='34b223b3e89f55eb3f680c214a22795ae8b80e0a98bee6162cf5cc90b110dc13'
    make=(ROOT/'tools/llvm-bpf/Makefile').read_text()
    assert re.search(r'^PKG_VERSION:=22\.1\.3$',make,re.M)
    source_sha=re.search(r'^PKG_HASH:=(\w+)$',make,re.M)[1]
    assert source_sha=='2488c33a959eafba1c44f253e5bbe7ac958eb53fa626298a3a5f4b87373767cd'
    archive=Path(os.environ['RUNNER_TEMP'])/filename
    url='https://downloads.openwrt.org/snapshots/targets/x86/64/'+filename
    if not archive.is_file():
        subprocess.run(['curl','--fail','--location','--silent','--show-error','--retry','2','--max-time','180',url,'--output',str(archive)],check=False)
    observed=digest(archive) if archive.is_file() else None
    verified=observed==expected
    if verified:
        subprocess.run(['tar','--zstd','-xf',str(archive)],check=True)
        assert (ROOT/'llvm-bpf/.llvm-version').read_text().strip()=='22.1.3'
        subprocess.run([str(ROOT/'llvm-bpf/bin/clang'),'--target=bpf','-x','c','-c','/dev/null','-o','/dev/null'],check=True)
    else:
        assert not (ROOT/'llvm-bpf').exists(), 'Unverified prebuilt compiler must not be used'
    # Re-resolve the Kconfig choice after the verified prebuilt was extracted,
    # or explicitly retain the source choice when that exact archive is absent.
    lines=(ROOT/'.config').read_text().splitlines()
    choices=['BPF_TOOLCHAIN_PREBUILT','BPF_TOOLCHAIN_BUILD_LLVM','BPF_TOOLCHAIN_HOST','BPF_TOOLCHAIN_NONE','USE_LLVM_BUILD','USE_LLVM_PREBUILT','USE_LLVM_HOST']
    lines=[x for x in lines if not any(x.startswith('CONFIG_'+c+'=') or x=='# CONFIG_'+c+' is not set' for c in choices)]
    lines.append('CONFIG_BPF_TOOLCHAIN_'+('PREBUILT' if verified else 'BUILD_LLVM')+'=y')
    (ROOT/'.config').write_text('\n'.join(lines)+'\n')
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('verified='+str(verified).lower()+'\n')
    save('llvm-bpf.json',{'needed':True,'mode':'verified prebuilt' if verified else 'OpenWrt source build','version':'22.1.3','archive_url':url,'expected_prebuilt_sha256':expected,'observed_prebuilt_sha256':observed,'source_archive_sha256':source_sha,'source_hash_enforced_by':'tools/llvm-bpf/Makefile and normal OpenWrt download rules'})

def modules():
    src=prepared()
    relatives=['net/mac80211/mac80211.ko','net/wireless/cfg80211.ko','drivers/net/wireless/ath/ath12k/ath12k.ko','drivers/net/wireless/ath/ath12k/wifi7/ath12k_wifi7.ko']
    items=[]
    for f in relatives:
        module=src/f
        assert module.is_file(),module
        header=run('readelf','-h',str(module))
        assert 'AArch64' in header,header
        info=run('modinfo',str(module))
        items.append({'file':f,'sha256':digest(module),'size':module.stat().st_size,'modinfo':info})
    bundle=ART/'compiled-modules'
    bundle.mkdir(exist_ok=True)
    for f in ['compat/compat.ko',*relatives]:
        module=src/f
        assert module.is_file(), module
        shutil.copy2(module,bundle/module.name)
    symvers=(src/'Module.symvers').read_text()
    required=['ath12k_dp_tx_complete_txbuf','ath12k_dp_tx_find_sta','ath12k_dp_tx_drop','ath12k_dp_link_peer_to_link_sta']
    exports=[line for line in symvers.splitlines() if len(line.split())>1 and line.split()[1] in required]
    assert {line.split()[1] for line in exports}==set(required),exports
    symbols=run('readelf','-sW',str(src/relatives[-1]))
    assert re.search(r'\bGLOBAL\s+DEFAULT\s+\d+\s+ath12k_wifi7_mac_tx_push_pending\b',symbols), 'Wi-Fi 7 pending scheduler missing'
    compiler_messages={}
    for logfile in ['kernel.log','mac80211-prepare.log','mac80211-compile.log']:
        text=(ART/logfile).read_text(errors='replace')
        compiler_messages[logfile]=[line for line in text.splitlines() if re.search(r': (?:warning|error):',line)]
    save('compiler-messages.json',compiler_messages)
    save('modules.json',{'modules':items,'exports':exports,'prepared_source_matches':True,'kbuild':'completed','modpost':'make compile returned success; required exports exist','hardware_acceptance':'not run by this workflow'})
    assert not compiler_messages['mac80211-compile.log'], 'Review compiler diagnostics in compiler-messages.json'

if __name__=='__main__':
    assert len(sys.argv)==2 and sys.argv[1] in ['provenance','config','prepared','llvm','modules']
    globals()[sys.argv[1]]()
    print('PASS official AQL source gate:',sys.argv[1])

# EnBL 사용법

EnBL은 Blender 에셋과 Enfusion(Arma Reforger) 에셋을 한곳에서 찾고, 내용을 보고, 변환하는 명령줄 프로그램입니다.

## 1. 준비

필요한 프로그램:

- Windows
- Visual Studio (`C++를 사용한 데스크톱 개발` 포함)
- Python 3.12
- Blender (`.blend`를 보거나 변환할 때)
- Arma Reforger Tools (`wb` 명령을 쓰거나 `.xob`를 만들 때. `.xob`를 여는 데는 필요 없음)

PowerShell에서 프로젝트 폴더로 이동한 뒤 C++ 코어를 빌드합니다. 처음 한 번, 그리고 `core/` 코드를 바꿨을 때만 하면 됩니다.

```powershell
cd "EnBL 폴더 경로"
powershell -ExecutionPolicy Bypass -File build.ps1
```

`build\Release\enbl_core.exe`가 생기면 성공입니다. clangd가 쓰는 `build\compile_commands.json`도 함께 만들어집니다.

이어서 `enbl` 명령을 설치합니다. 처음 한 번만 하면 됩니다.

```powershell
python -m pip install -e .
```

이제 새 터미널을 열면 **어느 폴더에서나** `enbl`을 쓸 수 있습니다. 출력 파일을 상대 경로로 쓰면 현재 폴더에 저장됩니다. 경로에 공백이 있으면 큰따옴표로 감쌉니다.

- 이 프로젝트 폴더를 그대로 사용하므로 코드를 고치면 바로 반영됩니다. 폴더를 옮기거나 이름을 바꿨다면 옮긴 폴더에서 위 명령을 다시 실행합니다.
- 제거: `python -m pip uninstall enbl`

```powershell
enbl --help          # 전체 명령
enbl list --help     # 명령 하나의 옵션
```

## 2. 빠른 시작

```powershell
# 1) 에셋 폴더 등록 (Enfusion 애드온, Blender 작업 폴더)
enbl add "$HOME\Documents\My Games\ArmaReforgerWorkbench\addons"
enbl add "D:\BlenderAssets"

# 2) 전체 목록 보기
enbl list

# 3) 에셋 내용 보기
enbl info "D:\BlenderAssets\Box.blend"

# 4) Enfusion용 FBX로 변환
enbl export "D:\BlenderAssets\Box.blend" "D:\BlenderAssets\Box.fbx"
```

## 3. 명령 설명

### 폴더 등록: `add`, `remove`, `roots`

```powershell
enbl add "D:\BlenderAssets"       # 등록
enbl roots                        # 등록한 폴더 보기
enbl remove "D:\BlenderAssets"    # 등록 해제
```

- 하위 폴더까지 모두 검색하므로 상위 폴더 하나만 등록하면 됩니다.
- `remove`는 목록에서만 뺍니다. 실제 파일은 지우지 않습니다.
- 목록은 `C:\Users\사용자이름\.enbl\library.json`에 저장됩니다.

### 목록과 검색: `list`

```powershell
enbl list                                # 전체
enbl list helmet                         # 경로에 helmet이 들어간 것
enbl list --source blender               # Blender 에셋만
enbl list --source enfusion --kind prefab
enbl list helmet --json                  # JSON으로 출력
```

등록한 폴더에 `.pak`이 있으면 안에 든 에셋도 함께 나옵니다. 경로는 `폴더/data.pak/안쪽 경로`로 표시됩니다.

검색은 대소문자를 구분하지 않습니다. 실행할 때마다 폴더를 새로 읽으므로 따로 갱신할 필요가 없습니다.

| 파일 | `--source` | `--kind` |
|---|---|---|
| `.et` | `enfusion` | `prefab` |
| `.emat` | `enfusion` | `material` |
| `.conf` | `enfusion` | `config` |
| `.layer` | `enfusion` | `layer` |
| `.ent` | `enfusion` | `world` |
| `.xob` | `enfusion` | `model` |
| `.edds` | `enfusion` | `texture` |
| `.blend` | `blender` | `scene` |
| `.fbx`, `.glb`, `.gltf` | `exchange` | `model` |
| `.anm`, `.asi`, `.aw` | `enfusion` | `animation` |

### 내용 보기: `info`

```powershell
enbl info "경로\Box.et"
enbl info "경로\Box.blend"
enbl info "경로\Box.et" --json
```

- **`.et`, `.emat`, `.conf`, `.layer`, `.ent`, `.asi`, `.aw`**: 내용을 트리로 보여주고, 참조하는 에셋의 실제 위치를 찾아줍니다.
- **`.blend`**: 오브젝트, 정점과 삼각형 수, 머티리얼, 텍스처, FBX 경고를 보여줍니다. Blender를 뒤에서 실행하므로 몇 초 걸립니다.
- **`.xob`**: `import`로 `.blend`를 만들어 확인합니다.
- **`.edds`, `.anm`, `.fbx`, `.glb`, `.gltf`, `.pak` 안의 파일**: 아직 `info`로 볼 수 없습니다.

참조 옆에 `등록한 폴더에 없음`이 나오면 게임 기본 에셋이거나, 그 파일이 있는 폴더를 등록하지 않은 것입니다.

애드온을 복사하면 GUID도 같아집니다. EnBL은 가장 가까운 폴더의 파일을 고르지만, 같은 애드온에 파일이 없으면 다른 애드온의 파일을 보여줄 수 있습니다.

### Enfusion 모델을 Blender로: `import`

```powershell
enbl import "D:\MyAddon\Assets\Box.xob" Box.blend        # 파일 경로
enbl import Zsh5.xob Helmet.blend                        # 등록한 폴더와 .pak에서 이름으로 찾기
enbl import Zsh5.xob Helmet.blend --force                # 덮어쓰기
```

`.xob` 하나로 다음이 모두 들어간 `.blend`를 만듭니다. 텍스처도 `.blend` 안에 저장되므로 이 파일만 옮겨도 됩니다.

| 항목 | 결과 |
|---|---|
| 모델 | LOD마다 오브젝트 하나 (`이름_LOD0`, `이름_LOD1`, ...). LOD0만 보이고 나머지는 숨김 |
| 정점 정보 | 노멀, 모든 UV, 정점 색 |
| 골격 | Armature, 뼈 계층, 정점 weight. 뼈가 있는 모델은 바로 포즈를 잡을 수 있음 |
| morph | Shape Key |
| 머티리얼 | `.emat`을 부모까지 읽어 Principled BSDF로 변환 |
| 텍스처 | `.edds`의 가장 큰 해상도. 색, roughness, 노멀, metalness, 투명도, 발광, 잎의 빛 투과를 연결 |

- **텍스처나 머티리얼을 찾을 수 없다는 경고**: 그 파일이 든 폴더를 `add`로 등록한 뒤 다시 실행합니다. 모드는 게임 기본 에셋을 자주 참조하므로, 이때는 게임의 `Arma Reforger\addons` 폴더를 등록합니다. 경고가 있어도 나머지는 변환됩니다.
- **머티리얼은 근사치입니다.** `MatPBRMulti`처럼 여러 층을 섞는 머티리얼은 첫 텍스처만 연결합니다. 나머지 텍스처는 Shader Editor에 연결되지 않은 노드로 남깁니다. AO도 연결하지 않습니다.
- **나무와 풀**: 계절이나 위치에 따라 잎 색을 바꾸는 텍스처(`WorldColorizeMap` 등)는 연결하지 않으므로 게임과 색이 조금 다를 수 있습니다.
- **가져오지 않는 것**: 충돌체, 포털, 볼륨.
- 게임이나 다른 사람의 모드에서 가져온 에셋을 배포하려면 해당 라이선스를 먼저 확인하세요.

### 건물, 차량, 캐릭터, 무기를 통째로: `import` + `.et`

프리팹(`.et`)을 주면 문, 창문, 가구, 바퀴, 옷, 손에 든 무기까지 게임에서 조립된 모습으로 가져옵니다.

```powershell
enbl import "PrefabLibrary/.../FarmHouse_E_1L01.et" House.blend   # 이름이 겹치면 긴 경로로
enbl import M151A2.et Car.blend
enbl import Character_US_AR.et Soldier.blend --anim p_hvy_erc_run_F.anm
```

준비물은 `map`과 같습니다(Arma Reforger Tools, 등록한 게임 `addons` 폴더). 별도의 Workbench를 화면 밖에서 10초쯤 실행하며, 열어 둔 Workbench는 건드리지 않습니다.

- **부품 계층**: 부품마다 오브젝트가 따로 있고 부모에 붙어 있습니다. 문, 바퀴, 탄창을 하나씩 움직일 수 있습니다.
- **골격**: 옷과 머리는 몸의 Armature 하나로 함께 움직입니다. 무기는 손 뼈에 붙습니다.
- 텍스처는 최대 2048이며 `.blend` 안에 저장됩니다. LOD0만 가져옵니다.
- 주머니나 가방 속 물건, 다쳤을 때만 보이는 상처 면은 뺍니다.

| 예 | 부품 | 걸린 시간 |
|---|---|---|
| 농가 (가구 포함) | 217 | 25초, 160MB |
| 병사 (옷, 무기) + 달리기 | 22 | 22초, 140MB |
| AK74 + 무기 애니메이션 12개 | 3 | 16초 |

아직 가져오지 않는 것: 조명, 데칼, 파티클, 소리.

### 애니메이션: `--anim`

`.xob`와 `.et` 모두에 쓸 수 있고, 여러 개를 이어 적을 수 있습니다.

```powershell
enbl list idle --kind animation                                    # 애니메이션 찾기
enbl import AnimTestChar_USSR_01.xob Char.blend --anim p_hvy_erc_run_F.anm
enbl import Rifle_AK74.et AK.blend --anim ak74_weapon.asi          # 세트를 통째로
```

| 입력 | 결과 |
|---|---|
| `.anm` | Action 하나 |
| `.asi` (애니메이션 세트) | 세트가 쓰는 모든 `.anm`. 세트 안의 이름(`Reload.Erc.Fire`)은 Action의 `enfusion_lines`에 남김 |
| `.aw` (작업 공간) | 작업 공간이 쓰는 모든 세트 |

- 클립마다 뼈가 가장 많이 겹치는 Armature에 연결합니다. 맞는 뼈가 없는 클립은 경고하고 뺍니다. 예를 들어 무기만 가져오면서 `.aw`를 주면 사람 동작은 빠집니다.
- 첫 클립이 바로 재생됩니다. 다른 클립은 Dope Sheet > Action Editor에서 고릅니다.
- **클립을 바꾸기 전에** Pose Mode에서 `A`, `Alt+G`, `Alt+R`, `Alt+S`로 자세를 비웁니다. 새 클립에 없는 뼈에는 이전 자세가 남기 때문입니다.
- **가산(additive) 클립**은 `enfusion_additive`가 `True`입니다. 혼자 쓰는 동작이 아니므로, NLA에서 다른 동작 위에 Combine으로 겹칩니다.
- 애니메이션이 없는 캐릭터는 기본 자세라서 무기가 손에서 떨어져 보입니다.

아직 안 되는 것:

- Blender에서 만든 애니메이션을 Enfusion으로 내보내기
- 애니메이션 그래프(`.agr`, `.agf`)의 전환 규칙, IK, 절차적 애니메이션(`.siga`), 이벤트(발소리 등)

### 맵의 구역을 Blender로: `map`

Enfusion 맵에서 정사각형 구역을 골라 지형, 건물, 나무, 소품, 도로, 전선, 물을 한 `.blend`로 만든다.

```powershell
enbl map Everon Town.blend --at 4700 7100 --size 200
enbl map "D:\MyAddon\Worlds\My.ent" My.blend --at 6000 6000
```

| 옵션 | 뜻 |
|---|---|
| `--at X Z` | 구역 중심의 맵 좌표(m). Workbench World Editor에 나오는 X와 Z다. 필수 |
| `--size` | 정사각형 한 변의 길이(m). 기본 200, 최대 2000 |
| `--texture-size` | 텍스처 최대 해상도. 기본 1024. 클로즈업 촬영이면 2048이나 4096 |
| `--force` | 이미 있는 파일을 덮어쓴다 |

준비물: Steam의 **Arma Reforger Tools**와, `enbl add`로 등록한 게임의 `addons` 폴더. 모드 맵은 그 모드가 의존하는 애드온 폴더도 등록해야 한다.

- 별도의 Workbench를 화면 밖에서 잠깐 실행한다. 이미 열어 둔 Workbench와 맵은 건드리지 않고, 맵을 저장하지도 않는다.
- 텍스처는 `Town_textures` 폴더에 따로 저장된다. `.blend`를 옮길 때 **이 폴더도 함께** 옮겨야 한다.
- 구역 중심이 Blender의 원점이고, 높이는 맵의 높이 그대로다. 맵의 Z는 Blender의 Y다. 원래 좌표는 Scene의 `enfusion_center`에 남는다.
- 같은 모델은 메시 하나를 함께 쓴다. 하나를 고치면 모두 바뀐다. 하나만 바꾸려면 Object > Relations > Make Single User를 쓴다.
- 지형 재질은 `Terrain` 오브젝트의 위치를 기준으로 칠해진다. 구역을 옮길 때는 전부 함께 옮긴다.
- 해와 하늘은 촬영을 시작할 수 있게 넣은 기본 조명이다. 맵의 시간과 날씨는 아니다.

아직 가져오지 않는 것:

- 땅에 자동으로 깔리는 풀과 잔돌(clutter)
- 데칼 엔티티, 맵에 놓인 조명, 강
- 지형 재질의 정확한 섞임 비율. 1m마다 가장 강한 재질을 읽어 경계를 부드럽게 했다
- 캐릭터와 차량처럼 게임을 시작해야 생기는 것

시간과 용량은 구역이 얼마나 빽빽한지에 달렸다. Everon 마을 기준:

| 구역 | 오브젝트 | 걸린 시간 | `.blend` | 텍스처 |
|---|---|---|---|---|
| 100m | 1,274 | 약 45초 | 50MB | 450MB |
| 400m | 15,735 | 약 2분 | 205MB | 940MB |

### 변환: `export`

```powershell
enbl export Box.blend Box.fbx           # Enfusion용
enbl export Box.blend Box.glb           # 다른 프로그램용
enbl export Box.blend Box.fbx --force   # 기존 파일 덮어쓰기
```

- 원본 `.blend`는 바뀌지 않습니다.
- 출력 폴더는 미리 만들어 두어야 합니다.
- 씬 전체를 변환합니다. 원하는 오브젝트만 골라서 변환하는 기능은 아직 없습니다.

FBX로 변환할 때 나오는 경고는 다음과 같습니다. 경고가 있어도 파일은 만들어집니다.

| 경고 | Blender에서 고치는 방법 |
|---|---|
| 회전/크기를 apply하지 않음 | Object Mode에서 선택 후 `Ctrl+A` → `Rotation & Scale` |
| 오브젝트 이름에 공백/특수문자 | `_`를 사용한 이름으로 변경 |
| 머티리얼 이름에 공백/특수문자/점 | `Metal.001` 같은 이름을 `Metal_01`로 변경 |

### Workbench 호출: `wb`

Workbench를 실행하고 NET API를 켠 상태에서 사용합니다.

```powershell
enbl wb                  # 연결 확인 (IsWorkbenchRunning)
enbl wb --port 5775      # 포트 지정 (기본값 5775)
```

파라미터는 JSON으로 넘깁니다. Windows PowerShell 5.1에서는 안쪽 큰따옴표 앞에 `\`를 붙여야 합니다.

```powershell
# Windows PowerShell 5.1
enbl wb OpenResource '{\"ResourceName\":\"{GUID}Prefabs/Box.et\"}'

# PowerShell 7.3 이상
enbl wb OpenResource '{"ResourceName":"{GUID}Prefabs/Box.et"}'
```

> 이 명령은 가짜 서버로만 테스트했습니다. 실제 Workbench와의 연결은 아직 확인하지 않았습니다.

## 4. Blender 모델을 Enfusion에 넣기

1. Blender에서 모델의 앞쪽이 `Y+`를 향하게 하고 저장합니다.
2. `enbl info 모델.blend`로 경고를 확인하고 고칩니다.
3. 애드온 폴더 안으로 내보냅니다.

   ```powershell
   enbl export "D:\BlenderAssets\Box.blend" "$HOME\Documents\My Games\ArmaReforgerWorkbench\addons\MyAddon\Assets\Box.fbx"
   ```

4. Workbench의 Resource Browser에서 FBX를 우클릭하고 `Register and Import` → `Model`을 선택합니다.
5. `.xob`가 만들어지면 프리팹에서 사용할 수 있습니다.

LOD는 이름 끝에 `_LOD0`, `_LOD1`을 붙입니다. 충돌체는 이름 앞에 `UBX_`(박스), `UCX_`(convex), `UTM_`(trimesh) 등을 붙입니다.

> 4번과 5번은 공식 문서의 절차입니다. EnBL로 만든 FBX를 실제로 import하는 것은 아직 확인하지 않았습니다.

## 5. 환경 변수

보통은 설정할 필요가 없습니다.

| 이름 | 용도 | 기본값 |
|---|---|---|
| `ENBL_BLENDER` | 사용할 `blender.exe` 경로 | 설치된 최신 버전 |
| `ENBL_WORKBENCH` | `map`이 쓸 `ArmaReforgerWorkbenchSteamDiag.exe` 경로 | Steam 기본 설치 위치 |
| `ENBL_HOME` | 설정 저장 폴더 | `~/.enbl` |
| `ENBL_CORE` | `enbl_core.exe` 경로 | `build/Release/enbl_core.exe` |

```powershell
$env:ENBL_BLENDER = "D:\Blender\blender.exe"   # 현재 PowerShell 창에만 적용
```

## 6. 문제 해결

| 메시지 | 해결 |
|---|---|
| `enbl` 명령을 찾을 수 없음 | 프로젝트 폴더에서 `python -m pip install -e .` 실행 후 새 터미널 열기. 그래도 안 되면 Python의 `Scripts` 폴더가 PATH에 있는지 확인 |
| `No module named enbl` | 프로젝트 폴더를 옮긴 경우. 옮긴 폴더에서 `python -m pip install -e .` 다시 실행 |
| `C++ 코어가 없습니다` | `build.ps1` 실행 |
| `등록된 폴더가 없습니다` | `add`로 폴더 등록 |
| `Blender를 찾을 수 없습니다` | `ENBL_BLENDER`에 경로 지정 |
| `이미 있는 파일입니다` | 다른 이름을 쓰거나 `--force` 추가 |
| Blender에서 모델이 회색으로만 보임 | 3D 화면에서 `Z` → `Material Preview`. 새로 `import`한 파일은 이 모드로 열림 |
| `에셋을 찾을 수 없습니다` | `list 이름`으로 확인하고, 없으면 폴더를 `add`로 등록 |
| `같은 이름이 N개입니다` | 표시된 전체 경로를 복사해서 사용 |
| `Workbench가 없습니다` | Steam에서 Arma Reforger Tools 설치, 또는 `ENBL_WORKBENCH`에 경로 지정 |
| `region is outside the terrain` | `--at` 좌표를 메시지에 나온 맵 범위 안으로 |
| `map` 결과의 텍스처가 분홍색 | `.blend` 옆에 `이름_textures` 폴더가 있는지 확인 |
| `unsupported XOB version` | 지원하는 형식은 `XOB9`뿐. Workbench에서 다시 import |
| `출력 폴더가 없습니다` | 폴더를 먼저 생성 |
| `cannot connect to Workbench` | Workbench 실행, NET API 설정, 포트 확인 |
| `JSON이 잘못되었습니다` | 위의 PowerShell 버전별 따옴표 사용법 확인 |
| 에디터에서 `file not found` 등 clangd 오류 | `build.ps1` 실행 후 VS Code에서 `Ctrl+Shift+P` → `clangd: Restart language server`. `.cpp` 파일을 추가했을 때도 `CMakeLists.txt`에 넣고 똑같이 실행 |
| `line N: missing '}'` 등 | 에셋 파일의 N번째 줄 근처 문법 확인 |

## 7. 테스트

```powershell
python -m pip install pytest   # 처음 한 번
python -m pytest
```

## 8. 실제 실행 결과

2026-12-31, Arma Reforger Workbench의 `addons` 폴더 하나를 등록하고 실행한 결과입니다.

```powershell
enbl list
```

에셋 **113개**를 찾았습니다. 읽기 오류는 없었고, 113개 모두 `info`가 쓰는 파서로 문제없이 파싱됐습니다.

| 종류 | 확장자 | 개수 |
|---|---|---|
| `material` | `.emat` | 36 |
| `config` | `.conf` | 33 |
| `prefab` | `.et` | 20 |
| `world` | `.ent` | 12 |
| `layer` | `.layer` | 12 |

| 애드온 | 개수 |
|---|---|
| AirportRecapture | 2 |
| Doodirtis | 3 |
| Firefight60 | 18 |
| MCPTestStory | 4 |
| MagicTest | 4 |
| MovieCalib | 48 |
| PsyConvoy | 10 |
| Test | 10 |
| TestMovie | 2 |
| ZeroHour | 12 |

<details>
<summary>전체 출력 보기 (앞쪽 공통 경로는 <code>&lt;addons&gt;</code>로 줄임)</summary>

```text
enfusion  world     <addons>/AirportRecapture/Worlds/AR_Airport.ent
enfusion  layer     <addons>/AirportRecapture/Worlds/AR_Airport_Layers/default.layer
enfusion  prefab    <addons>/Doodirtis/Prefabs/Doodritis/DOOD_Ep1Director.et
enfusion  world     <addons>/Doodirtis/Worlds/Doodritis_Ep1.ent
enfusion  layer     <addons>/Doodirtis/Worlds/Doodritis_Ep1_Layers/default.layer
enfusion  config    <addons>/Firefight60/Configs/Story/A1.conf
enfusion  config    <addons>/Firefight60/Configs/Story/A2.conf
enfusion  config    <addons>/Firefight60/Configs/Story/A3.conf
enfusion  config    <addons>/Firefight60/Configs/Story/ZeroHour.conf
enfusion  material  <addons>/Firefight60/Data/Story/Look_day_bleached.emat
enfusion  material  <addons>/Firefight60/Data/Story/Look_dusk_pink.emat
enfusion  material  <addons>/Firefight60/Data/Story/Look_dust.emat
enfusion  material  <addons>/Firefight60/Data/Story/Look_interior.emat
enfusion  material  <addons>/Firefight60/Data/Story/Look_night_blue.emat
enfusion  material  <addons>/Firefight60/Data/Story/Look_night_fire.emat
enfusion  material  <addons>/Firefight60/Data/Story/Look_night_green.emat
enfusion  material  <addons>/Firefight60/Data/Story/Look_night_nvg.emat
enfusion  prefab    <addons>/Firefight60/Prefabs/Story/STRY_Director.et
enfusion  prefab    <addons>/Firefight60/Prefabs/Story/ZH_Orb_Blue.et
enfusion  prefab    <addons>/Firefight60/Prefabs/Story/ZH_Orb_Violet.et
enfusion  prefab    <addons>/Firefight60/Prefabs/Story/ZH_Orb_White.et
enfusion  world     <addons>/Firefight60/Worlds/ZeroHour.ent
enfusion  layer     <addons>/Firefight60/Worlds/ZeroHour_Layers/default.layer
enfusion  config    <addons>/MCPTestStory/Configs/Story/Doodritis_Ep01.conf
enfusion  prefab    <addons>/MCPTestStory/Prefabs/Story/STRY_Director.et
enfusion  world     <addons>/MCPTestStory/Worlds/Doodritis_Ep01.ent
enfusion  layer     <addons>/MCPTestStory/Worlds/Doodritis_Ep01_Layers/default.layer
enfusion  config    <addons>/MagicTest/Configs/Story/MagicTest.conf
enfusion  prefab    <addons>/MagicTest/Prefabs/Story/STRY_Director.et
enfusion  world     <addons>/MagicTest/Worlds/MagicTest.ent
enfusion  layer     <addons>/MagicTest/Worlds/MagicTest_Layers/default.layer
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_fog.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_n0.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_n1.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_n2.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_n3.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_r1.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_r2.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_r3.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_r5.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_r6.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_r7.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_reel.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_t0.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_t1.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_t2.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_t3.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_t4.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_t5.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/Calib_warm.conf
enfusion  config    <addons>/MovieCalib/Configs/Story/ZeroHour.conf
enfusion  material  <addons>/MovieCalib/Data/Story/Look_day_bleached.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Look_dusk_pink.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Look_dust.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Look_interior.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Look_night_blue.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Look_night_fire.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Look_night_green.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Look_night_nvg.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe00.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe01.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe02.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe03.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe04.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe05.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe06.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe07.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe08.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe09.emat
enfusion  material  <addons>/MovieCalib/Data/Story/Probe10.emat
enfusion  material  <addons>/MovieCalib/Data/Story/ZH_Orb_Blue.emat
enfusion  material  <addons>/MovieCalib/Data/Story/ZH_Orb_Violet.emat
enfusion  material  <addons>/MovieCalib/Data/Story/ZH_Orb_White.emat
enfusion  prefab    <addons>/MovieCalib/Prefabs/Story/STRY_Director.et
enfusion  prefab    <addons>/MovieCalib/Prefabs/Story/ZH_Orb_Blue.et
enfusion  prefab    <addons>/MovieCalib/Prefabs/Story/ZH_Orb_Violet.et
enfusion  prefab    <addons>/MovieCalib/Prefabs/Story/ZH_Orb_White.et
enfusion  world     <addons>/MovieCalib/Worlds/ZeroHour.ent
enfusion  layer     <addons>/MovieCalib/Worlds/ZeroHour_Layers/default.layer
enfusion  config    <addons>/PsyConvoy/Configs/Story/ZeroHour.conf
enfusion  material  <addons>/PsyConvoy/Data/Story/ZH_Orb_Blue.emat
enfusion  material  <addons>/PsyConvoy/Data/Story/ZH_Orb_Violet.emat
enfusion  material  <addons>/PsyConvoy/Data/Story/ZH_Orb_White.emat
enfusion  prefab    <addons>/PsyConvoy/Prefabs/Story/STRY_Director.et
enfusion  prefab    <addons>/PsyConvoy/Prefabs/Story/ZH_Orb_Blue.et
enfusion  prefab    <addons>/PsyConvoy/Prefabs/Story/ZH_Orb_Violet.et
enfusion  prefab    <addons>/PsyConvoy/Prefabs/Story/ZH_Orb_White.et
enfusion  world     <addons>/PsyConvoy/Worlds/ZeroHour.ent
enfusion  layer     <addons>/PsyConvoy/Worlds/ZeroHour_Layers/default.layer
enfusion  config    <addons>/Test/Configs/Story/AbleArcher.conf
enfusion  config    <addons>/Test/Configs/Story/CainPatrol.conf
enfusion  config    <addons>/Test/Configs/Story/ThirteenthLamp.conf
enfusion  prefab    <addons>/Test/Prefabs/Story/STRY_Director.et
enfusion  world     <addons>/Test/Worlds/AbleArcher.ent
enfusion  layer     <addons>/Test/Worlds/AbleArcher_Layers/default.layer
enfusion  world     <addons>/Test/Worlds/CainPatrol.ent
enfusion  layer     <addons>/Test/Worlds/CainPatrol_Layers/default.layer
enfusion  world     <addons>/Test/Worlds/ThirteenthLamp.ent
enfusion  layer     <addons>/Test/Worlds/ThirteenthLamp_Layers/default.layer
enfusion  world     <addons>/TestMovie/TestMovie.ent
enfusion  layer     <addons>/TestMovie/TestMovie_Layers/default.layer
enfusion  config    <addons>/ZeroHour/Configs/Story/ZeroHour.conf
enfusion  material  <addons>/ZeroHour/Data/Story/ZH_Orb_Blue.emat
enfusion  material  <addons>/ZeroHour/Data/Story/ZH_Orb_Violet.emat
enfusion  material  <addons>/ZeroHour/Data/Story/ZH_Orb_White.emat
enfusion  config    <addons>/ZeroHour/Dev/f1.conf
enfusion  config    <addons>/ZeroHour/Dev/t2.conf
enfusion  prefab    <addons>/ZeroHour/Prefabs/Story/STRY_Director.et
enfusion  prefab    <addons>/ZeroHour/Prefabs/Story/ZH_Orb_Blue.et
enfusion  prefab    <addons>/ZeroHour/Prefabs/Story/ZH_Orb_Violet.et
enfusion  prefab    <addons>/ZeroHour/Prefabs/Story/ZH_Orb_White.et
enfusion  world     <addons>/ZeroHour/Worlds/ZeroHour.ent
enfusion  layer     <addons>/ZeroHour/Worlds/ZeroHour_Layers/default.layer
총 113개
```

</details>

# EnBL 사용법

EnBL은 Blender 에셋과 Enfusion(Arma Reforger) 에셋을 한곳에서 찾고, 내용을 보고, 변환하는 명령줄 프로그램입니다.

## 1. 준비

필요한 프로그램:

- Windows
- Visual Studio (`C++를 사용한 데스크톱 개발` 포함)
- Python 3.12
- Blender (`.blend`를 보거나 변환할 때)
- Arma Reforger Tools (`wb` 명령을 쓰거나 `.xob`를 만들 때)

PowerShell에서 프로젝트 폴더로 이동한 뒤 C++ 코어를 빌드합니다. 처음 한 번, 그리고 `core/` 코드를 바꿨을 때만 하면 됩니다.

```powershell
cd "EnBL 폴더 경로"
powershell -ExecutionPolicy Bypass -File build.ps1
```

`build\Release\enbl_core.exe`가 생기면 성공입니다. clangd가 쓰는 `build\compile_commands.json`도 함께 만들어집니다.

모든 명령은 **프로젝트 폴더에서** `python -m enbl`로 실행합니다. 경로에 공백이 있으면 큰따옴표로 감쌉니다.

```powershell
python -m enbl --help          # 전체 명령
python -m enbl list --help     # 명령 하나의 옵션
```

## 2. 빠른 시작

```powershell
# 1) 에셋 폴더 등록 (Enfusion 애드온, Blender 작업 폴더)
python -m enbl add "$HOME\Documents\My Games\ArmaReforgerWorkbench\addons"
python -m enbl add "D:\BlenderAssets"

# 2) 전체 목록 보기
python -m enbl list

# 3) 에셋 내용 보기
python -m enbl info "D:\BlenderAssets\Box.blend"

# 4) Enfusion용 FBX로 변환
python -m enbl export "D:\BlenderAssets\Box.blend" "D:\BlenderAssets\Box.fbx"
```

## 3. 명령 설명

### 폴더 등록: `add`, `remove`, `roots`

```powershell
python -m enbl add "D:\BlenderAssets"       # 등록
python -m enbl roots                        # 등록한 폴더 보기
python -m enbl remove "D:\BlenderAssets"    # 등록 해제
```

- 하위 폴더까지 모두 검색하므로 상위 폴더 하나만 등록하면 됩니다.
- `remove`는 목록에서만 뺍니다. 실제 파일은 지우지 않습니다.
- 목록은 `C:\Users\사용자이름\.enbl\library.json`에 저장됩니다.

### 목록과 검색: `list`

```powershell
python -m enbl list                                # 전체
python -m enbl list helmet                         # 경로에 helmet이 들어간 것
python -m enbl list --source blender               # Blender 에셋만
python -m enbl list --source enfusion --kind prefab
python -m enbl list helmet --json                  # JSON으로 출력
```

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

### 내용 보기: `info`

```powershell
python -m enbl info "경로\Box.et"
python -m enbl info "경로\Box.blend"
python -m enbl info "경로\Box.et" --json
```

- **`.et`, `.emat`, `.conf`, `.layer`, `.ent`**: 내용을 트리로 보여주고, 참조하는 에셋의 실제 위치를 찾아줍니다.
- **`.blend`**: 오브젝트, 정점과 삼각형 수, 머티리얼, 텍스처, FBX 경고를 보여줍니다. Blender를 뒤에서 실행하므로 몇 초 걸립니다.
- **`.xob`, `.edds`, `.fbx`, `.glb`, `.gltf`**: 아직 내용을 볼 수 없습니다.

참조 옆에 `등록한 폴더에 없음`이 나오면 게임 기본 에셋이거나, 그 파일이 있는 폴더를 등록하지 않은 것입니다.

애드온을 복사하면 GUID도 같아집니다. EnBL은 가장 가까운 폴더의 파일을 고르지만, 같은 애드온에 파일이 없으면 다른 애드온의 파일을 보여줄 수 있습니다.

### 변환: `export`

```powershell
python -m enbl export Box.blend Box.fbx           # Enfusion용
python -m enbl export Box.blend Box.glb           # 다른 프로그램용
python -m enbl export Box.blend Box.fbx --force   # 기존 파일 덮어쓰기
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
python -m enbl wb                  # 연결 확인 (IsWorkbenchRunning)
python -m enbl wb --port 5775      # 포트 지정 (기본값 5775)
```

파라미터는 JSON으로 넘깁니다. Windows PowerShell 5.1에서는 안쪽 큰따옴표 앞에 `\`를 붙여야 합니다.

```powershell
# Windows PowerShell 5.1
python -m enbl wb OpenResource '{\"ResourceName\":\"{GUID}Prefabs/Box.et\"}'

# PowerShell 7.3 이상
python -m enbl wb OpenResource '{"ResourceName":"{GUID}Prefabs/Box.et"}'
```

> 이 명령은 가짜 서버로만 테스트했습니다. 실제 Workbench와의 연결은 아직 확인하지 않았습니다.

## 4. Blender 모델을 Enfusion에 넣기

1. Blender에서 모델의 앞쪽이 `Y+`를 향하게 하고 저장합니다.
2. `python -m enbl info 모델.blend`로 경고를 확인하고 고칩니다.
3. 애드온 폴더 안으로 내보냅니다.

   ```powershell
   python -m enbl export "D:\BlenderAssets\Box.blend" "$HOME\Documents\My Games\ArmaReforgerWorkbench\addons\MyAddon\Assets\Box.fbx"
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
| `ENBL_HOME` | 설정 저장 폴더 | `~/.enbl` |
| `ENBL_CORE` | `enbl_core.exe` 경로 | `build/Release/enbl_core.exe` |

```powershell
$env:ENBL_BLENDER = "D:\Blender\blender.exe"   # 현재 PowerShell 창에만 적용
```

## 6. 문제 해결

| 메시지 | 해결 |
|---|---|
| `No module named enbl` | 프로젝트 폴더로 이동한 뒤 실행 |
| `C++ 코어가 없습니다` | `build.ps1` 실행 |
| `등록된 폴더가 없습니다` | `add`로 폴더 등록 |
| `Blender를 찾을 수 없습니다` | `ENBL_BLENDER`에 경로 지정 |
| `이미 있는 파일입니다` | 다른 이름을 쓰거나 `--force` 추가 |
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

# EnBL

Blender와 Enfusion(Arma Reforger Workbench) 에셋을 한 프로그램에서 찾고, 보고, 변환한다.

- `core/`: C++20 코어. 폴더와 `.pak` 스캔, `.xob`/`.anm`/`.edds`/텍스트 에셋 해석, Workbench NET API 통신
- `enbl/`: Python CLI. 화면 출력, 폴더 등록, Blender background 실행

## 준비

Windows, Visual Studio(C++ 도구), Python 3.12, Blender가 필요하다.

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
python -m pip install -e .   # 어디서나 enbl 명령 사용
```

## 사용법

자세한 설명은 [HOW_USE.md](HOW_USE.md)에 있다.

```powershell
enbl add "D:\MyAssets"               # 폴더 등록
enbl list                             # 전체 목록
enbl list helmet --source blender     # 검색
enbl info "D:\MyAssets\Box.et"        # 트리와 참조
enbl info "D:\MyAssets\Box.blend"     # 오브젝트, 머티리얼, 경고
enbl import Box.xob Box.blend         # 텍스처, 골격 포함
enbl import House.et House.blend       # 건물, 차량, 캐릭터를 통째로
enbl import Rifle_AK74.et AK.blend --anim ak74_weapon.asi   # 애니메이션 포함
enbl map Everon Town.blend --at 4700 7100 --size 200   # 맵 구역을 통째로
enbl export Box.blend Box.fbx         # Enfusion용 FBX
enbl wb                               # Workbench 연결 확인
enbl wb OpenResource '{\"ResourceName\":\"...\"}'
```

FBX를 애드온 폴더에 내보낸 뒤, Workbench의 Resource Browser에서 `Register and Import`를 누르면 `.xob`가 만들어진다.

환경 변수: `ENBL_BLENDER`(blender.exe 경로), `ENBL_WORKBENCH`(Workbench 실행 파일 경로), `ENBL_HOME`(설정 폴더, 기본값 `~/.enbl`), `ENBL_CORE`(코어 실행 파일 경로)

## 참고

`.xob`, `.anm`, `.edds`, `.pak`, `.rdb`, `.terr`, `.ttile` 포맷 정보는 [arma-file-formats-rs](https://github.com/arma-tools/arma-file-formats-rs)(MIT)를 참고했다.

## 테스트

```powershell
python -m pytest
```

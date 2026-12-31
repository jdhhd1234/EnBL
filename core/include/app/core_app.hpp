#pragma once
#include <cstdint>
#include <string>
#include <vector>

// Python CLI가 호출하는 명령을 실행한다.
// 경로와 본문은 인코딩 문제를 피하려고 stdin에서 받는다. 글자는 UTF-8이다.
class CoreApp
{
public:
    // 반환값은 프로세스 종료 코드다.
    int run(const std::vector<std::string>& arguments);

private:
    void scan();
    void parse();
    void convertXob();
    void convertAnm();
    void convertEdds(std::uint32_t maxSize);
    void readTerrain();
    void readTerrainTile();
    void callWorkbench(const std::string& portText);
    std::string readInput() const;
};

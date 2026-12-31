#pragma once
#include <string>
#include <vector>

struct XobLod;
struct XobModel;

// 모델을 Python이 읽는 형식으로 만든다: JSON 한 줄, 그 뒤에 4바이트 값 배열들.
// 배열 순서는 enbl/blender_import.py의 읽는 순서와 같아야 한다.
class XobPackage
{
public:
    std::string build(const XobModel& model) const;

private:
    std::string describeLod(const XobLod& lod) const;
    void appendLodData(std::string& out, const XobLod& lod) const;

    template <typename Value>
    void appendArray(std::string& out, const std::vector<Value>& values) const;
};

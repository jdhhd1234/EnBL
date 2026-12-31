#pragma once
#include <filesystem>
#include <string>
#include <string_view>
#include <unordered_map>

class BinaryReader;

// resourceDatabase.rdb에서 에셋 경로별 GUID를 읽는다.
// pak에는 .meta가 없어서, 이동한 에셋을 찾으려면 이 목록이 필요하다.
class RdbReader
{
public:
    // 결과의 key는 소문자 경로, 값은 16자리 대문자 HEX다.
    std::unordered_map<std::string, std::string> readGuids(const std::filesystem::path& path) const;

    std::string toLower(std::string text) const;

private:
    std::string_view readString(BinaryReader& reader) const;
};

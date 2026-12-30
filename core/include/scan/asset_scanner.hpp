#pragma once
#include <atomic>
#include <cstdint>
#include <filesystem>
#include <string>
#include <string_view>
#include <vector>

struct AssetRecord
{
    std::filesystem::path path;
    std::string source; // enfusion, blender, exchange
    std::string kind;
    std::string guid;
    std::string error;
    std::vector<std::string> references; // "{GUID}경로" 형태
    std::uintmax_t size = 0;
    bool isText = false;
};

struct AssetType
{
    std::string_view extension;
    std::string_view source;
    std::string_view kind;
    bool isText = false;
};

// 폴더에서 Blender와 Enfusion 에셋을 함께 찾아 같은 형식으로 정리한다.
class AssetScanner
{
public:
    std::vector<AssetRecord> scan(const std::vector<std::filesystem::path>& roots);

    // 폴더를 끝까지 읽지 못한 경우의 메시지.
    const std::vector<std::string>& getWarnings() const;

    std::string toJson(const AssetRecord& record) const;

private:
    void collect(const std::filesystem::path& root);
    void addFile(const std::filesystem::path& path);
    void processQueue();
    void processRecord(AssetRecord& record) const;
    bool readFile(const std::filesystem::path& path, std::string& content) const;
    std::vector<std::string> findResourceNames(std::string_view content) const;
    bool isGuid(std::string_view text) const;

    std::vector<AssetRecord> records;
    std::vector<std::string> warnings;
    std::atomic<std::size_t> nextRecord = 0;
};

#include "scan/asset_scanner.hpp"
#include "enfusion/pak_reader.hpp"
#include "enfusion/rdb_reader.hpp"
#include "json/json_writer.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <exception>
#include <fstream>
#include <system_error>
#include <thread>
#include <utility>

std::vector<AssetRecord> AssetScanner::scan(const std::vector<std::filesystem::path>& roots)
{
    records.clear();
    warnings.clear();
    guidFolder.clear();
    nextRecord = 0;

    for (const std::filesystem::path& root : roots)
    {
        collect(root);
    }

    // 등록한 폴더가 서로 겹쳐도 같은 파일은 한 번만 남긴다.
    std::ranges::sort(records, {}, &AssetRecord::path);
    const auto duplicates = std::ranges::unique(records, {}, &AssetRecord::path);
    records.erase(duplicates.begin(), duplicates.end());

    {
        const std::size_t threadCount = std::clamp<std::size_t>(std::thread::hardware_concurrency(), 1, 8);
        std::vector<std::jthread> workers;
        for (std::size_t i = 0; i < threadCount; ++i)
        {
            workers.emplace_back(&AssetScanner::processQueue, this);
        }
    }
    return std::move(records);
}

const std::vector<std::string>& AssetScanner::getWarnings() const
{
    return warnings;
}

void AssetScanner::collect(const std::filesystem::path& root)
{
    const auto options = std::filesystem::directory_options::skip_permission_denied;
    std::error_code error;
    std::filesystem::recursive_directory_iterator it(root, options, error);
    const std::filesystem::recursive_directory_iterator end;

    while (!error && it != end)
    {
        std::error_code fileError;
        if (it->is_regular_file(fileError))
        {
            addFile(it->path());
        }
        it.increment(error);
    }

    if (error)
    {
        addWarning(root, "folder scan stopped (error " + std::to_string(error.value()) + ")");
    }
}

void AssetScanner::addFile(const std::filesystem::path& path)
{
    if (path.extension() == ".pak")
    {
        addPak(path);
        return;
    }
    AssetRecord record;
    if (findType(path, record))
    {
        records.push_back(std::move(record));
    }
}

void AssetScanner::addPak(const std::filesystem::path& path)
{
    loadGuids(path.parent_path());
    const RdbReader rdb;
    try
    {
        PakReader reader;
        for (const PakEntry& entry : reader.readEntries(path))
        {
            AssetRecord record;
            // pak 안의 파일은 "폴더/data.pak/안쪽 경로"로 표시한다.
            if (findType(path / std::u8string(entry.path.begin(), entry.path.end()), record))
            {
                record.pak = path;
                record.offset = entry.offset;
                record.packedSize = entry.packedSize;
                record.size = entry.size;
                record.isCompressed = entry.isCompressed;
                const auto guid = pakGuids.find(rdb.toLower(entry.path));
                if (guid != pakGuids.end())
                {
                    record.guid = guid->second;
                }
                records.push_back(std::move(record));
            }
        }
    }
    catch (const std::exception& exception)
    {
        addWarning(path, exception.what());
    }
}

void AssetScanner::loadGuids(const std::filesystem::path& folder)
{
    if (folder == guidFolder)
    {
        return; // 게임 폴더처럼 pak이 여러 개여도 한 번만 읽는다.
    }
    guidFolder = folder;
    pakGuids.clear();
    const std::filesystem::path path = folder / "resourceDatabase.rdb";
    if (!std::filesystem::exists(path))
    {
        return;
    }
    try
    {
        const RdbReader reader;
        pakGuids = reader.readGuids(path);
    }
    catch (const std::exception& exception)
    {
        addWarning(path, exception.what());
    }
}

void AssetScanner::addWarning(const std::filesystem::path& path, const std::string& message)
{
    const std::u8string name = path.generic_u8string();
    warnings.push_back(std::string(name.begin(), name.end()) + ": " + message);
}

bool AssetScanner::findType(const std::filesystem::path& path, AssetRecord& record) const
{
    static constexpr std::array<AssetType, 16> types = {{
        { ".et", "enfusion", "prefab", true },
        { ".emat", "enfusion", "material", true },
        { ".conf", "enfusion", "config", true },
        { ".layer", "enfusion", "layer", true },
        { ".ent", "enfusion", "world", true },
        { ".xob", "enfusion", "model", false },
        { ".anm", "enfusion", "animation", false },
        { ".asi", "enfusion", "animation", true },
        { ".aw", "enfusion", "animation", true },
        { ".edds", "enfusion", "texture", false },
        { ".terr", "enfusion", "terrain", false },
        { ".ttile", "enfusion", "terrain", false },
        { ".blend", "blender", "scene", false },
        { ".fbx", "exchange", "model", false },
        { ".glb", "exchange", "model", false },
        { ".gltf", "exchange", "model", false },
    }};

    const std::u8string rawExtension = path.extension().u8string();
    std::string extension(rawExtension.begin(), rawExtension.end());
    for (char& c : extension)
    {
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    }

    const auto type = std::ranges::find(types, std::string_view(extension), &AssetType::extension);
    if (type == types.end())
    {
        return false;
    }

    record.path = path;
    record.source = type->source;
    record.kind = type->kind;
    record.isText = type->isText;
    return true;
}

void AssetScanner::processQueue()
{
    std::size_t index = nextRecord.fetch_add(1);
    while (index < records.size())
    {
        try
        {
            processRecord(records[index]);
        }
        catch (const std::exception& exception)
        {
            records[index].error = exception.what();
        }
        index = nextRecord.fetch_add(1);
    }
}

void AssetScanner::processRecord(AssetRecord& record) const
{
    if (!record.pak.empty())
    {
        return; // 크기는 목록에서 읽었고, 내용은 필요할 때만 읽는다.
    }
    std::error_code error;
    const std::uintmax_t size = std::filesystem::file_size(record.path, error);
    if (error)
    {
        record.error = "cannot read file size";
        return;
    }
    record.size = size;
    if (record.source != "enfusion")
    {
        return;
    }

    std::string content;
    std::filesystem::path metaPath = record.path;
    metaPath += ".meta";
    if (readFile(metaPath, content))
    {
        const std::vector<std::string> names = findResourceNames(content);
        if (!names.empty())
        {
            record.guid = names.front().substr(1, 16);
        }
    }

    if (!record.isText)
    {
        return;
    }
    if (!readFile(record.path, content))
    {
        record.error = "cannot read file";
        return;
    }
    record.references = findResourceNames(content);
    std::ranges::sort(record.references);
    const auto duplicates = std::ranges::unique(record.references);
    record.references.erase(duplicates.begin(), duplicates.end());
}

bool AssetScanner::readFile(const std::filesystem::path& path, std::string& content) const
{
    content.clear();
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file)
    {
        return false;
    }
    content.resize(static_cast<std::size_t>(file.tellg()));
    file.seekg(0);
    file.read(content.data(), static_cast<std::streamsize>(content.size()));
    return static_cast<bool>(file);
}

std::vector<std::string> AssetScanner::findResourceNames(std::string_view content) const
{
    // 형식: "{16자리 HEX}경로". 경로가 없는 "{HEX}"는 내부 ID라서 제외한다.
    const std::size_t prefixLength = 19;
    std::vector<std::string> names;
    std::size_t start = content.find("\"{");

    while (start != std::string_view::npos)
    {
        std::size_t next = start + 2;
        const std::size_t end = content.find_first_of("\"\n", start + 1);
        const bool hasPath = end != std::string_view::npos && content[end] == '"' && end > start + prefixLength;
        if (hasPath && content[start + 18] == '}' && isGuid(content.substr(start + 2, 16)))
        {
            names.emplace_back(content.substr(start + 1, end - start - 1));
            next = end + 1;
        }
        start = content.find("\"{", next);
    }
    return names;
}

bool AssetScanner::isGuid(std::string_view text) const
{
    return text.size() == 16
        && text.find_first_not_of("0123456789ABCDEFabcdef") == std::string_view::npos;
}

std::string AssetScanner::toJson(const AssetRecord& record) const
{
    const JsonWriter json;
    const std::u8string path = record.path.generic_u8string();

    std::string out = "{\"path\":";
    json.appendString(out, std::string(path.begin(), path.end()));
    out += ",\"source\":";
    json.appendString(out, record.source);
    out += ",\"kind\":";
    json.appendString(out, record.kind);
    out += ",\"guid\":";
    json.appendString(out, record.guid);
    out += ",\"size\":" + std::to_string(record.size);
    if (!record.pak.empty())
    {
        const std::u8string pak = record.pak.generic_u8string();
        out += ",\"pak\":";
        json.appendString(out, std::string(pak.begin(), pak.end()));
        out += ",\"offset\":" + std::to_string(record.offset);
        out += ",\"packed_size\":" + std::to_string(record.packedSize);
        out += ",\"compressed\":" + std::to_string(record.isCompressed);
    }
    out += ",\"references\":";
    json.appendStringArray(out, record.references);
    out += ",\"error\":";
    json.appendString(out, record.error);
    out += '}';
    return out;
}

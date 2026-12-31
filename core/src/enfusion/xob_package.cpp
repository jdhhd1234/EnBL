#include "enfusion/xob_package.hpp"
#include "enfusion/xob_reader.hpp"
#include "json/json_writer.hpp"

#include <format>

std::string XobPackage::build(const XobModel& model) const
{
    const JsonWriter json;
    std::string out = "{\"materials\":[";
    for (std::size_t i = 0; i < model.materials.size(); ++i)
    {
        if (i > 0)
        {
            out += ',';
        }
        out += "{\"name\":";
        json.appendString(out, model.materials[i].name);
        out += ",\"path\":";
        json.appendString(out, model.materials[i].path);
        out += '}';
    }

    out += "],\"bones\":[";
    for (std::size_t i = 0; i < model.bones.size(); ++i)
    {
        const XobBone& bone = model.bones[i];
        if (i > 0)
        {
            out += ',';
        }
        out += "{\"name\":";
        json.appendString(out, bone.name);
        out += std::format(",\"parent\":{},\"translation\":[{},{},{}],\"rotation\":[{},{},{},{}]}}",
            bone.parent, bone.translation[0], bone.translation[1], bone.translation[2],
            bone.rotation[0], bone.rotation[1], bone.rotation[2], bone.rotation[3]);
    }

    out += "],\"morphs\":";
    json.appendStringArray(out, model.morphNames);
    out += ",\"lods\":[";
    for (std::size_t i = 0; i < model.lods.size(); ++i)
    {
        if (i > 0)
        {
            out += ',';
        }
        out += describeLod(model.lods[i]);
    }
    out += "]}\n";

    for (const XobLod& lod : model.lods)
    {
        appendLodData(out, lod);
    }
    return out;
}

std::string XobPackage::describeLod(const XobLod& lod) const
{
    std::string out = std::format(
        "{{\"factor\":{},\"triangles\":{},\"vertices\":{},\"uv_sets\":{},\"colors\":{},\"skinned\":{},\"morphs\":[",
        lod.factor, lod.triangleMaterials.size(), lod.positions.size() / 3, lod.uvs.size(),
        lod.hasColors, lod.isSkinned);
    for (std::size_t i = 0; i < lod.morphs.size(); ++i)
    {
        if (i > 0)
        {
            out += ',';
        }
        out += std::format("[{},{}]", lod.morphs[i].morph, lod.morphs[i].vertices.size());
    }
    return out + "]}";
}

void XobPackage::appendLodData(std::string& out, const XobLod& lod) const
{
    appendArray(out, lod.indices);
    appendArray(out, lod.triangleMaterials);
    appendArray(out, lod.positions);
    appendArray(out, lod.normals);
    for (const std::vector<float>& uvs : lod.uvs)
    {
        appendArray(out, uvs);
    }
    appendArray(out, lod.colors);
    appendArray(out, lod.skinBones);
    appendArray(out, lod.skinWeights);
    for (const XobMorph& morph : lod.morphs)
    {
        appendArray(out, morph.vertices);
        appendArray(out, morph.offsets);
    }
}

template <typename Value>
void XobPackage::appendArray(std::string& out, const std::vector<Value>& values) const
{
    static_assert(sizeof(Value) == 4);
    out.append(reinterpret_cast<const char*>(values.data()), values.size() * sizeof(Value));
}

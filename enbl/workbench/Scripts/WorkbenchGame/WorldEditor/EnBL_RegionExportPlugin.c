#ifdef WORKBENCH
//! 맵의 정사각형 구역에 있는 모델, 도로, 지형 높이를 $profile:enbl_region.jsonl로 내보낸다.
//! enbl이 별도 Workbench에서 실행한다. 맵은 열기만 하고 저장하지 않는다.
[WorkbenchPluginAttribute(name: "EnBL Region Export", description: "Export a map region for Blender", wbModules: {"ResourceManager"})]
class EnBL_RegionExportPlugin : WorkbenchPlugin
{
	protected static const string OUTPUT_FILE = "$profile:enbl_region.jsonl";
	protected static const int POLL_TIME = 500; // ms
	protected static const int STABLE_POLLS = 6;
	protected static const int MAX_POLLS = 240;

	protected ref FileHandle m_File;
	protected WorldEditorAPI m_API;
	protected BaseWorld m_World;
	protected vector m_vCenter;
	protected float m_fHalfSize;
	protected ref array<IEntity> m_aEntities = {};
	protected ref set<IEntity> m_Visited = new set<IEntity>();

	//------------------------------------------------------------------------------------------------
	override void RunCommandline()
	{
		int exitCode = 1;
		if (Export())
			exitCode = 0;

		Workbench.Exit(exitCode);
	}

	//------------------------------------------------------------------------------------------------
	protected bool Export()
	{
		ResourceManager resourceManager = Workbench.GetModule(ResourceManager);
		string worldPath, centerX, centerZ, size;
		resourceManager.GetCmdLine("-enblWorld", worldPath);
		resourceManager.GetCmdLine("-enblX", centerX);
		resourceManager.GetCmdLine("-enblZ", centerZ);
		resourceManager.GetCmdLine("-enblSize", size);
		m_fHalfSize = size.ToFloat() * 0.5;

		m_File = FileIO.OpenFile(OUTPUT_FILE, FileMode.WRITE);
		if (!m_File)
			return false;

		if (!OpenWorld(worldPath))
			return Fail("cannot open world " + worldPath);

		m_vCenter = Vector(centerX.ToFloat(), 0, centerZ.ToFloat());

		vector terrainMin, terrainMax;
		WorldEditor worldEditor = Workbench.GetModule(WorldEditor);
		if (!worldEditor.GetTerrainBounds(terrainMin, terrainMax))
			return Fail("world has no terrain");

		if (m_vCenter[0] + m_fHalfSize <= terrainMin[0] || m_vCenter[0] - m_fHalfSize >= terrainMax[0]
			|| m_vCenter[2] + m_fHalfSize <= terrainMin[2] || m_vCenter[2] - m_fHalfSize >= terrainMax[2])
			return Fail(string.Format("region is outside the terrain (x %1..%2, z %3..%4)", terrainMin[0], terrainMax[0], terrainMin[2], terrainMax[2]));

		WriteTerrain(terrainMin, terrainMax);
		if (!FindEntities())
			return Fail("world did not finish loading");

		foreach (IEntity entity : m_aEntities)
		{
			WriteEntity(entity);
		}
		m_File.WriteLine("{\"type\":\"end\"}");
		m_File.Close();
		return true;
	}

	//------------------------------------------------------------------------------------------------
	protected bool OpenWorld(string path)
	{
		Workbench.OpenModule(WorldEditor);
		WorldEditor worldEditor = Workbench.GetModule(WorldEditor);
		if (!worldEditor || !worldEditor.SetOpenedResource(path))
			return false;

		Sleep(1000);
		m_API = worldEditor.GetApi();
		if (!m_API)
			return false;

		m_World = m_API.GetWorld();
		return m_World != null;
	}

	//------------------------------------------------------------------------------------------------
	protected bool Fail(string message)
	{
		m_File.WriteLine("{\"type\":\"error\",\"message\":" + Quote(message) + "}");
		m_File.Close();
		return false;
	}

	//------------------------------------------------------------------------------------------------
	//! 구역을 덮는 지형 격자의 높이를 한 줄에 한 행씩 쓴다.
	protected void WriteTerrain(vector terrainMin, vector terrainMax)
	{
		float cell = m_API.GetTerrainUnitScale();
		int startX = Math.Floor((Math.Max(m_vCenter[0] - m_fHalfSize, terrainMin[0]) - terrainMin[0]) / cell);
		int startZ = Math.Floor((Math.Max(m_vCenter[2] - m_fHalfSize, terrainMin[2]) - terrainMin[2]) / cell);
		int endX = Math.Ceil((Math.Min(m_vCenter[0] + m_fHalfSize, terrainMax[0]) - terrainMin[0]) / cell);
		int endZ = Math.Ceil((Math.Min(m_vCenter[2] + m_fHalfSize, terrainMax[2]) - terrainMin[2]) / cell);

		string ocean = "null";
		if (m_World.IsOcean())
			ocean = m_World.GetOceanBaseHeight().ToString();

		array<ResourceName> materials = {};
		m_API.GetSurfaceMaterials(0, materials);
		string materialList;
		foreach (int i, ResourceName material : materials)
		{
			if (i > 0)
				materialList += ",";

			materialList += Quote(material);
		}
		m_File.WriteLine("{\"type\":\"surfaces\",\"materials\":[" + materialList + "]}");

		m_File.WriteLine(string.Format("{\"type\":\"terrain\",\"cell\":%1,\"min\":[%2,%3],\"start\":[%4,%5],\"count\":[%6,%7],\"ocean\":%8}",
			cell, terrainMin[0], terrainMin[2], startX, startZ, endX - startX + 1, endZ - startZ + 1, ocean));

		for (int z = startZ; z <= endZ; z++)
		{
			string row = "{\"type\":\"heights\",\"values\":[";
			for (int x = startX; x <= endX; x++)
			{
				if (x > startX)
					row += ",";

				row += m_API.GetTerrainSurfaceY(terrainMin[0] + x * cell, terrainMin[2] + z * cell).ToString();
			}
			m_File.WriteLine(row + "]}");
		}
	}

	//------------------------------------------------------------------------------------------------
	//! 맵을 연 뒤에도 나무가 묶음으로 계속 생기므로, 개수가 한동안 그대로일 때까지 다시 찾는다.
	protected bool FindEntities()
	{
		vector mins = Vector(m_vCenter[0] - m_fHalfSize, -10000, m_vCenter[2] - m_fHalfSize);
		vector maxs = Vector(m_vCenter[0] + m_fHalfSize, 10000, m_vCenter[2] + m_fHalfSize);
		int stablePolls;
		for (int i = 0; i < MAX_POLLS && stablePolls < STABLE_POLLS; i++)
		{
			int previous = m_aEntities.Count();
			m_World.QueryEntitiesByAABB(mins, maxs, AddEntity);
			stablePolls++;
			if (i == 0 || m_aEntities.Count() != previous)
				stablePolls = 0;

			Sleep(POLL_TIME);
		}
		return stablePolls == STABLE_POLLS;
	}

	//------------------------------------------------------------------------------------------------
	protected bool AddEntity(IEntity entity)
	{
		if (m_Visited.Insert(entity))
			m_aEntities.Insert(entity);

		return true;
	}

	//------------------------------------------------------------------------------------------------
	protected void WriteEntity(notnull IEntity entity)
	{
		string className = entity.ClassName();
		IEntitySource source = m_API.EntityToSource(entity);
		if (source && className == "RoadEntity")
		{
			WriteRoad(entity, source);
			return;
		}
		if (source && className == "PowerlineEntity")
		{
			WriteCables(entity, source);
			return;
		}
		if (source && className == "LakeGeneratorEntity" && source.GetParent())
		{
			WriteLake(entity, source);
			return;
		}

		VObject object = entity.GetVObject();
		if (!object || !(entity.GetFlags() & EntityFlags.VISIBLE))
		{
			m_File.WriteLine("{\"type\":\"skipped\",\"class\":" + Quote(className) + "}");
			return;
		}

		vector transform[4];
		entity.GetWorldTransform(transform);
		string line = "{\"type\":\"model\",\"class\":" + Quote(className) + ",\"model\":" + Quote(object.GetResourceName());
		line += ",\"matrix\":[" + Numbers(transform[0]) + "," + Numbers(transform[1]) + "," + Numbers(transform[2]) + "," + Numbers(transform[3] - m_vCenter) + "]";
		line += ",\"materials\":{" + GetMaterialOverrides(source) + "}}";
		m_File.WriteLine(line);
	}

	//------------------------------------------------------------------------------------------------
	//! 프리팹이 바꿔 끼운 머티리얼을 "원래 이름":"새 머티리얼" 목록으로 돌려준다.
	protected string GetMaterialOverrides(IEntitySource source)
	{
		string result;
		if (!source)
			return result;

		for (int i = 0, count = source.GetComponentCount(); i < count; i++)
		{
			IEntityComponentSource component = source.GetComponent(i);
			if (component.GetClassName() != "MeshObject")
				continue;

			BaseContainerList materials = component.GetObjectArray("Materials");
			if (!materials)
				continue;

			for (int j = 0, materialCount = materials.Count(); j < materialCount; j++)
			{
				string original;
				ResourceName assigned;
				materials.Get(j).Get("SourceMaterial", original);
				materials.Get(j).Get("AssignedMaterial", assigned);
				if (assigned.IsEmpty())
					continue;

				if (!result.IsEmpty())
					result += ",";

				result += Quote(original) + ":" + Quote(assigned);
			}
		}
		return result;
	}

	//------------------------------------------------------------------------------------------------
	protected void WriteRoad(notnull IEntity entity, notnull IEntitySource source)
	{
		ResourceName material;
		float width, vScale;
		int sortBias;
		bool isClosed;
		source.Get("Material", material);
		source.Get("Width", width);
		source.Get("VScale", vScale);
		source.Get("MatSortBias", sortBias);
		source.Get("IsClosedSpline", isClosed);

		string line = "{\"type\":\"road\",\"material\":" + Quote(material) + ",\"width\":" + width.ToString() + ",\"v_scale\":" + vScale.ToString();
		line += ",\"sort\":" + sortBias.ToString() + ",\"closed\":" + isClosed.ToString();
		m_File.WriteLine(line + ",\"points\":[" + GetPoints(entity, source.GetObjectArray("SplinePoints"), "Position") + "]}");
	}

	//------------------------------------------------------------------------------------------------
	protected void WriteCables(notnull IEntity entity, notnull IEntitySource source)
	{
		BaseContainerList cables = source.GetObjectArray("Cables");
		ResourceName material;
		source.Get("Material", material);
		string line = "{\"type\":\"cables\",\"material\":" + Quote(material);
		line += ",\"starts\":[" + GetPoints(entity, cables, "StartPoint") + "]";
		m_File.WriteLine(line + ",\"ends\":[" + GetPoints(entity, cables, "EndPoint") + "]}");
	}

	//------------------------------------------------------------------------------------------------
	//! 호수의 윤곽선은 부모 도형에 있다.
	protected void WriteLake(notnull IEntity entity, notnull IEntitySource source)
	{
		IEntitySource shape = source.GetParent();
		ResourceName material;
		float offset;
		source.Get("m_MaterialName", material);
		source.Get("m_fWaterSurfaceOffset", offset);
		string line = "{\"type\":\"lake\",\"material\":" + Quote(material) + ",\"offset\":" + offset.ToString();
		m_File.WriteLine(line + ",\"points\":[" + GetPoints(m_API.SourceToEntity(shape), shape.GetObjectArray("Points"), "Position") + "]}");
	}

	//------------------------------------------------------------------------------------------------
	protected string GetPoints(IEntity entity, BaseContainerList list, string key)
	{
		string result;
		if (!entity || !list)
			return result;

		vector transform[4];
		entity.GetWorldTransform(transform);
		for (int i = 0, count = list.Count(); i < count; i++)
		{
			vector position;
			list.Get(i).Get(key, position);
			if (i > 0)
				result += ",";

			result += "[" + Numbers(position.Multiply4(transform) - m_vCenter) + "]";
		}
		return result;
	}

	//------------------------------------------------------------------------------------------------
	protected string Numbers(vector value)
	{
		return value[0].ToString() + "," + value[1].ToString() + "," + value[2].ToString();
	}

	//------------------------------------------------------------------------------------------------
	protected string Quote(string text)
	{
		text.Replace("\\", "/");
		text.Replace("\"", "'");
		text.Replace("\n", " ");
		text.Replace("\r", " ");
		text.Replace("\t", " ");
		return "\"" + text + "\"";
	}
}
#endif // WORKBENCH

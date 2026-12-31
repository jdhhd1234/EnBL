#ifdef WORKBENCH
//! 프리팹 하나를 빈 맵에 놓고, 자식까지 모든 모델과 붙은 뼈를 $profile:enbl_region.jsonl로 내보낸다.
//! 문, 바퀴, 옷처럼 컴포넌트가 만드는 자식도 포함된다. 맵은 저장하지 않는다.
[WorkbenchPluginAttribute(name: "EnBL Prefab Export", description: "Export a prefab for Blender", wbModules: {"ResourceManager"})]
class EnBL_PrefabExportPlugin : EnBL_RegionExportPlugin
{
	protected static const string EMPTY_WORLD = "worlds/Tests/TestFramework/empty.ent";

	//------------------------------------------------------------------------------------------------
	override protected bool Export()
	{
		ResourceManager resourceManager = Workbench.GetModule(ResourceManager);
		string prefab;
		resourceManager.GetCmdLine("-enblPrefab", prefab);
		m_vCenter = vector.Zero;

		m_File = FileIO.OpenFile(OUTPUT_FILE, FileMode.WRITE);
		if (!m_File)
			return false;

		if (!OpenWorld(EMPTY_WORLD))
			return Fail("cannot open world " + EMPTY_WORLD);

		// 맵에 원래 있던 하늘과 바닥은 m_Visited에 남아 결과에서 빠진다.
		vector mins = "-10000 -10000 -10000";
		vector maxs = "10000 10000 10000";
		m_World.QueryEntitiesByAABB(mins, maxs, AddEntity);
		m_aEntities.Clear();

		m_API.BeginEntityAction();
		IEntitySource source = m_API.CreateEntity(prefab, "", m_API.GetCurrentEntityLayerId(), null, vector.Zero, vector.Zero);
		m_API.EndEntityAction();
		if (!source)
			return Fail("cannot create prefab " + prefab);

		IEntity root = m_API.SourceToEntity(source);
		if (!root)
			return Fail("prefab has no entity " + prefab);

		int count, stablePolls;
		for (int i = 0; i < MAX_POLLS && stablePolls < STABLE_POLLS; i++)
		{
			Sleep(POLL_TIME);
			AddHierarchy(root);
			// 가구처럼 Hierarchy 컴포넌트가 없는 자식은 엔티티 트리에 없다.
			m_World.QueryEntitiesByAABB(mins, maxs, AddEntity);
			stablePolls++;
			if (m_aEntities.Count() != count)
				stablePolls = 0;

			count = m_aEntities.Count();
		}

		foreach (IEntity entity : m_aEntities)
		{
			WritePart(entity);
		}
		m_File.WriteLine("{\"type\":\"end\"}");
		m_File.Close();
		return true;
	}

	//------------------------------------------------------------------------------------------------
	//! 부모가 항상 자식보다 먼저 온다.
	protected void AddHierarchy(notnull IEntity entity)
	{
		AddEntity(entity);
		IEntity child = entity.GetChildren();
		while (child)
		{
			AddHierarchy(child);
			child = child.GetSibling();
		}
	}

	//------------------------------------------------------------------------------------------------
	protected int FindParent(notnull IEntity entity)
	{
		if (entity.GetParent())
			return m_aEntities.Find(entity.GetParent());

		IEntitySource source = m_API.EntityToSource(entity);
		if (!source || !source.GetParent())
			return -1;

		return m_aEntities.Find(m_API.SourceToEntity(source.GetParent()));
	}

	//------------------------------------------------------------------------------------------------
	protected void WritePart(notnull IEntity entity)
	{
		string model;
		VObject object = entity.GetVObject();
		if (object)
			model = object.GetResourceName();

		ResourceName prefab;
		EntityPrefabData data = entity.GetPrefabData();
		if (data && data.GetPrefab())
			prefab = data.GetPrefab().GetResourceName();

		vector transform[4];
		entity.GetWorldTransform(transform);
		string line = "{\"type\":\"part\",\"class\":" + Quote(entity.ClassName()) + ",\"prefab\":" + Quote(prefab) + ",\"model\":" + Quote(model);
		line += ",\"parent\":" + FindParent(entity).ToString() + ",\"bone\":" + Quote(GetParentBone(entity));
		line += ",\"visible\":" + IsShown(entity).ToString();
		line += ",\"matrix\":[" + Numbers(transform[0]) + "," + Numbers(transform[1]) + "," + Numbers(transform[2]) + "," + Numbers(transform[3]) + "]";
		// 편집기의 자세가 기본 자세와 달라서, 뼈에 붙은 부품은 뼈 기준 위치를 따로 쓴다.
		entity.GetLocalTransform(transform);
		line += ",\"local\":[" + Numbers(transform[0]) + "," + Numbers(transform[1]) + "," + Numbers(transform[2]) + "," + Numbers(transform[3]) + "]";
		line += ",\"materials\":{" + GetMaterialOverrides(FindSource(entity, prefab)) + "}}";
		m_File.WriteLine(line);
	}

	//------------------------------------------------------------------------------------------------
	//! 주머니나 탄입대 속 아이템은 NO_LINK라서 게임에서도 그려지지 않는다.
	protected bool IsShown(notnull IEntity entity)
	{
		return (entity.GetFlags() & EntityFlags.VISIBLE) && !(entity.GetFlags() & EntityFlags.NO_LINK);
	}

	//------------------------------------------------------------------------------------------------
	//! 컴포넌트가 만든 자식은 편집기 원본이 없으므로 프리팹에서 읽는다.
	protected IEntitySource FindSource(notnull IEntity entity, ResourceName prefab)
	{
		IEntitySource source = m_API.EntityToSource(entity);
		if (source || prefab.IsEmpty())
			return source;

		Resource resource = Resource.Load(prefab);
		if (!resource.IsValid())
			return null;

		return resource.GetResource().ToEntitySource();
	}

	//------------------------------------------------------------------------------------------------
	protected string GetParentBone(notnull IEntity entity)
	{
		IEntity parent = entity.GetParent();
		if (!parent || entity.GetPivot() == -1)
			return "";

		array<string> bones = {};
		parent.GetAnimation().GetBoneNames(bones);
		foreach (string bone : bones)
		{
			if (parent.GetAnimation().GetBoneIndex(bone) == entity.GetPivot())
				return bone;
		}
		return "";
	}
}
#endif // WORKBENCH

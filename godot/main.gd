extends Node3D

const Grid = preload("res://grid.gd")
const Output = preload("res://output.gd")
const SEA = """
shader_type spatial;
render_mode depth_draw_opaque;
varying vec3 pos;
void vertex(){pos=(MODEL_MATRIX*vec4(VERTEX,1.)).xyz;}
void fragment(){
	vec2 p=pos.xz;
	float s=sin(p.y*2.1+p.x*.2+TIME)*cos(p.x*.4-TIME*.5);
	NORMAL=normalize(NORMAL+vec3(.028*s,.018*s,.0));
	float f=pow(1.-max(dot(NORMAL,VIEW),0.),3.);
	ALBEDO=mix(vec3(.008,.072,.108),vec3(.26,.62,.68),f+.022*s);
	ROUGHNESS=.24;
	METALLIC=.22;
}
"""
var grid
var cam = Camera3D.new()
var sun = DirectionalLight3D.new()
var terrain = Node3D.new()
var surface = StandardMaterial3D.new()
var chunks = {}
var lod = {}
var pivot = Vector3(0,5,0)
var yaw = 0.0
var pitch = .84
var distance = 690.0
var flat = false
var busy = false
var lang = OS.get_locale_language()=="ru"
var layer = CanvasLayer.new()
var main
var source
var seed_input
var brush
var radius
var density
var quality
var format
var status
var stats
var progress
var clock
var info
var show_fill = false
var path = "res://korea.wbs"
var dragging = false
var previous = []
var running_seed = 42
var user_map = ""
var output_dir = OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS).path_join("WorldBuilderStudio/Exports")
var recording = false

func t(en,ru):
	return ru if lang else en

func _ready():
	add_child(terrain)
	add_child(cam)
	add_child(sun)
	add_child(layer)
	cam.near = .2
	cam.far = 8000
	cam.fov = 54
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 1200
	sun.directional_shadow_blend_splits = true
	var env = Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = Sky.new()
	var sky = ProceduralSkyMaterial.new()
	sky.sky_top_color = Color("467eb3")
	sky.sky_horizon_color = Color("cbe3e1")
	env.sky.sky_material = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = .76
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.fog_enabled = true
	env.fog_density = .00028
	env.fog_light_color = Color("a8d3e1")
	env.ssr_enabled = true
	cam.environment = env
	var sea = MeshInstance3D.new()
	sea.mesh = PlaneMesh.new()
	sea.mesh.size = Vector2(6500,6500)
	var mat = ShaderMaterial.new()
	mat.shader = Shader.new()
	mat.shader.code = SEA
	sea.material_override = mat
	add_child(sea)
	surface.vertex_color_use_as_albedo = true
	surface.vertex_color_is_srgb = true
	surface.cull_mode = BaseMaterial3D.CULL_DISABLED
	surface.roughness = .94
	if not FileAccess.file_exists(path):
		path = ""
	recording = "--tour" in OS.get_cmdline_user_args()
	if recording:
		lang = false
	ui()
	await generate()
	if not grid:
		get_tree().quit(1)
		return
	if "--render-test" in OS.get_cmdline_user_args() and OS.get_environment("WBS_TEST_DIR")!="":
		output_dir=OS.get_environment("WBS_TEST_DIR")
		closeup()
		distance=57
		update_camera()
		for i in 50:
			await get_tree().process_frame
		print("LOD ",lod.values())
		quality.select(4 if "--cinematic" in OS.get_cmdline_user_args() else 3)
		await snapshot()
		print(status.text)
		get_tree().quit()
	elif "--smoke" in OS.get_cmdline_user_args():
		await smoke()
	elif recording:
		await tour()

func panel(x,y,w,h):
	var p = PanelContainer.new()
	var box = StyleBoxFlat.new()
	box.bg_color = Color("0b1e2bf5")
	box.border_color = Color("375362")
	box.set_border_width_all(1)
	box.set_corner_radius_all(10)
	box.content_margin_left = 15
	box.content_margin_right = 15
	box.content_margin_top = 12
	box.content_margin_bottom = 12
	p.add_theme_stylebox_override("panel",box)
	p.position = Vector2(x,y)
	p.custom_minimum_size = Vector2(w,h)
	main.add_child(p)
	var v = VBoxContainer.new()
	p.add_child(v)
	v.add_theme_constant_override("separation",7)
	return v

func label(parent,value,size=15,col="bdd2dc"):
	var l = Label.new()
	l.text = value
	l.add_theme_font_size_override("font_size",size)
	l.add_theme_color_override("font_color",Color(col))
	parent.add_child(l)
	return l

func style(b,accent=false):
	for key in ["normal","hover","pressed","focus"]:
		var box = StyleBoxFlat.new()
		box.bg_color = Color("56d8ba" if accent else "193544") if key=="normal" else Color("316b70")
		box.set_corner_radius_all(6)
		box.content_margin_left=10
		box.content_margin_right=10
		b.add_theme_stylebox_override(key,box)
	b.custom_minimum_size.y=34
	b.add_theme_color_override("font_color",Color("09202c" if accent else "eef6fa"))
	b.focus_mode = Control.FOCUS_NONE

func button(parent,value,cb,accent=false):
	var b = Button.new()
	b.text = value
	parent.add_child(b)
	style(b,accent)
	b.pressed.connect(func():
		if not busy:
			cb.call())
	return b

func menu(parent,items):
	var b = OptionButton.new()
	for item in items:
		b.add_item(item)
	parent.add_child(b)
	style(b)
	return b

func slider(parent,a,b,value):
	var s = HSlider.new()
	s.min_value = a
	s.max_value = b
	s.value = value
	s.custom_minimum_size.y=22
	parent.add_child(s)
	return s

func ui():
	if main:
		main.queue_free()
	main = Control.new()
	main.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(main)
	var top = HBoxContainer.new()
	panel(18,14,1404,62).add_child(top)
	top.add_theme_constant_override("separation",10)
	label(top,"  ◈   WORLD BUILDER",22,"67e5c4")
	label(top,"STUDIO    /   0.3.0       ",18,"ffffff")
	button(top,"  3D  ",func(): set_view(false))
	button(top,"  2D  ",func(): set_view(true))
	button(top,t("Overview","Обзор"),home)
	button(top,t("Fly closer","Приблизить"),closeup)
	button(top,t("Render PNG","Снимок PNG"),snapshot,true)
	button(top,t("Credits","Лицензии"),credits)
	button(top,"EN / RU",func():
		lang = not lang
		ui()
		describe())
	var left = panel(18,94,242,360)
	label(left,t("01    WORLD","01    МИР"),15,"67e5c4")
	source = menu(left,[t("South Korea","Южная Корея"),t("Procedural","Процедурный"),t("Local terrain","Локальная карта")])
	source.select(1 if path=="" else 0 if path.begins_with("res:") else 2)
	button(left,t("Open terrain.wbs","Открыть terrain.wbs"),open_file)
	label(left,t("Procedural seed","Ключ генерации"))
	seed_input = SpinBox.new()
	seed_input.max_value = 999999
	seed_input.value = running_seed
	left.add_child(seed_input)
	label(left,t("Terrain detail","Детализация"))
	density=menu(left,["1×    1025","2×    2049","4×    4097"])
	density.select(2 if not grid else int(log(grid.factor)/log(2)))
	button(left,t("Generate world","Создать мир"),generate,true)
	info = label(left,"",14)
	info.custom_minimum_size.x=205
	info.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var mark = CheckButton.new()
	mark.text=t("Show filled cells","Показать пропуски")
	mark.button_pressed=show_fill
	left.add_child(mark)
	mark.toggled.connect(func(on):
		show_fill=on
		lod.clear())
	var right = panel(1174,94,248,370)
	label(right,t("02    SCULPT","02    РЕЛЬЕФ"),15,"67e5c4")
	brush = menu(right,[t("Navigate","Навигация"),t("Raise","Поднять"),t("Lower","Опустить"),t("Road","Дорога"),t("Forest","Лес"),t("Buildings","Застройка"),t("Water","Вода"),t("Meadow","Луг")])
	label(right,t("Brush radius","Радиус кисти"))
	radius = slider(right,1,34,6)
	button(right,t("Undo stroke","Отменить штрих"),undo)
	label(right,t("Sun position","Положение солнца"))
	clock = slider(right,0,24,15)
	clock.value_changed.connect(light)
	light(15)
	label(right,t("03    EXPORT","03    ЭКСПОРТ"),15,"67e5c4")
	format = menu(right,["PNG   /   "+t("Atlas","Атлас"),"R16   /   Heightmap","GLB   /   3D","OBJ   /   3D","GeoJSON   /   Points"])
	quality = menu(right,["Low    1024","Medium    2048","High    4096","Ultra    8192","Cinematic    16384"])
	quality.select(2)
	button(right,t("Export layer","Экспорт слоя"),save_layer,true)
	button(right,t("Open exports","Открыть папку"),func():
		DirAccess.make_dir_recursive_absolute(output_dir)
		OS.shell_open(output_dir))
	var foot = panel(18,804,1404,80)
	var row = HBoxContainer.new()
	foot.add_child(row)
	status = label(row,"",16,"67e5c4")
	status.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	stats = label(row,"")
	progress = ProgressBar.new()
	progress.show_percentage = false
	progress.custom_minimum_size.y=6
	foot.add_child(progress)
	label(foot,t("WASD  Move     Q/E  Height     Right drag  Orbit     Wheel  Zoom     Left drag  Paint     Shift  Fast","WASD  Движение     Q/E  Высота     ПКМ  Обзор     Колесо  Масштаб     ЛКМ  Кисть     Shift  Быстрее"),14)
	if grid:
		progress.value=100

func light(hour):
	var power = sin((hour-6)*PI/12)
	sun.rotation_degrees=Vector3(-max(3.0,55*power),hour*15-140,0)
	sun.light_energy=max(0.0,1.10*power)
	sun.light_color=Color("ffb078").lerp(Color("fff6dc"),max(0.0,power))
	cam.environment.background_energy_multiplier=max(.08,power)
	cam.environment.ambient_light_energy=max(.15,.58*power)

func credits():
	var win = Window.new()
	win.title = "World Builder Studio   /   Licenses"
	win.size=Vector2i(920,630)
	var text = TextEdit.new()
	text.editable=false
	text.wrap_mode=TextEdit.LINE_WRAPPING_BOUNDARY
	text.text=FileAccess.get_file_as_string("res://map-credits.txt")+"\n\n"+Engine.get_license_text()+"\n"
	text.text+=JSON.stringify(Engine.get_copyright_info(),"  ")+"\n"
	for k in Engine.get_license_info():
		text.text+="\n"+k+"\n"+Engine.get_license_info()[k]
	win.add_child(text)
	text.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(win)
	win.close_requested.connect(win.queue_free)
	win.popup_centered()

func open_file():
	var dialog = FileDialog.new()
	dialog.file_mode=FileDialog.FILE_MODE_OPEN_FILE
	dialog.access=FileDialog.ACCESS_FILESYSTEM
	dialog.filters=PackedStringArray(["*.wbs ; Studio terrain"])
	dialog.file_selected.connect(func(file):
		user_map=file
		source.select(2)
		generate()
		dialog.queue_free())
	add_child(dialog)
	dialog.popup_centered(Vector2i(920,610))

func describe():
	info.text = (t("Procedural island","Созданный остров") if path=="" else t("South Korea","Южная Корея") if path.begins_with("res:") else path.get_file())+"\n"+t("Generated trees & buildings","Деревья и здания созданы процедурно")
	if path!="":
		info.text+="\n"+t("Filled cells: ","Заполнено ячеек: ")+str(grid.synthetic)
	info.text+="\nLOD  ·  "+str(grid.factor*1024+1)+" × "+str(grid.factor*1024+1)
	status.text = t("Ready  /  ","Готово  /  ")+info.text.get_slice("\n",0)

func generate():
	if busy:
		return
	busy=true
	status.text=t("Preparing terrain…","Построение поверхности…")
	progress.value=2
	await get_tree().process_frame
	await get_tree().process_frame
	var candidate = Grid.new()
	candidate.factor=1<<density.selected
	var selected = ["res://korea.wbs","",user_map][source.selected]
	running_seed = int(seed_input.value)
	var proc = source.selected==1
	var task=Thread.new()
	var builder=candidate.island.bind(running_seed) if proc else candidate.read_map.bind(selected)
	if task.start(builder)!=OK:
		status.text=t("Cannot start worker","Ошибка запуска")
		busy=false
		return
	progress.indeterminate=true
	while task.is_alive():
		await get_tree().process_frame
	var result=task.wait_to_finish()
	progress.indeterminate=false
	if not proc and (selected=="" or not result):
		status.text=t("Open a valid Geo Builder terrain.wbs first","Сначала откройте terrain.wbs из Geo Builder")
		busy=false
		return
	grid=candidate
	path=selected
	previous.clear()
	for child in terrain.get_children():
		child.queue_free()
	chunks.clear()
	lod.clear()
	home()
	status.text=t("Building terrain and vegetation","Создание рельефа и растительности")
	for j in 8:
		for i in 8:
			refresh(Vector2i(i,j))
		progress.value=12+11*(j+1)
		await get_tree().process_frame
	describe()
	busy=false

func set_view(on):
	flat=on
	cam.projection=Camera3D.PROJECTION_ORTHOGONAL if on else Camera3D.PROJECTION_PERSPECTIVE
	update_camera()

func home():
	pivot=Vector3(0,1,0)
	distance=1010 if path=="" else 855
	yaw=0
	pitch=1.04
	set_view(false)

func closeup():
	if not grid:
		return
	pivot=grid.point(506,384) if path.begins_with("res:") else grid.point(365,435)
	distance=142
	pitch=.48
	yaw=-.54
	set_view(false)

func update_camera():
	var p = 1.5706 if flat else pitch
	var a = 0.0 if flat else yaw
	cam.size=distance*1.15
	cam.position = pivot+Vector3(sin(a)*cos(p),sin(p),cos(a)*cos(p))*distance
	cam.look_at(pivot,Vector3.UP)
	cam.environment.fog_density=.00018 if not flat else 0.0
	sun.directional_shadow_max_distance=clampf(distance*1.8,180,1800)

func refresh(key):
	var center = grid.point(key.x*128+64,key.y*128+64)
	var dist = center.distance_to(cam.position)
	var step = 1 if dist<300 else 2 if dist<1020 else 4
	if flat:
		step=1 if distance<380 else 2
	if not flat and dist<165 and grid.factor>=2:
		step=.5
	if not flat and dist<88 and grid.factor==4:
		step=.25
	if dist>max(600,distance*1.7) and not flat:
		step=0
	if lod.get(key,-1)==step:
		return false
	if chunks.has(key):
		chunks[key].queue_free()
		chunks.erase(key)
	lod[key]=step
	if step==0:
		return true
	var chunk = MeshInstance3D.new()
	chunk.mesh = grid.tile(key.x*128,key.y*128,step,show_fill)
	chunk.material_override=surface
	terrain.add_child(chunk)
	chunks[key]=chunk
	if step<=2:
		populate(chunk,key,step)
	return true

func populate(chunk,key,step):
	var trees=[]
	var blocks=[]
	var rng=RandomNumberGenerator.new()
	rng.seed=key.x*701+key.y*1231+running_seed
	for i in (12000 if step<1 else 5400 if step==1 else 420):
		var x=key.x*128+rng.randi_range(0,127)
		var z=key.y*128+rng.randi_range(0,127)
		var idx=z*1025+x
		var k=grid.biomes[idx]
		if grid.heights[idx]<=0 or grid.roads[idx] or (k!=1 and k!=7):
			continue
		var p=grid.point(x,z)
		if step<1:
			p.y=grid.sample(x,z)
		var scale_y=rng.randf_range(.42,1.12)
		if k==7:
			scale_y*=rng.randf_range(1.2,2.7)
		var basis = Basis(Vector3.UP,rng.randf()*PI if k==1 else .28).scaled(Vector3(.56,scale_y,.56))
		var dest = trees if k==1 else blocks
		dest.append(Transform3D(basis,p+Vector3.UP*(scale_y*.38-.22)))
	for group in [trees,blocks]:
		if group.is_empty():
			continue
		var pine = group==trees
		var mesh
		if pine:
			mesh=CylinderMesh.new()
			mesh.radial_segments=6
			mesh.rings=1
			mesh.top_radius=0
			mesh.bottom_radius=.7
			mesh.height=1.4
		else:
			mesh=BoxMesh.new()
		var mat=StandardMaterial3D.new()
		mat.albedo_color=Color("245a42") if pine else Color("e4dbc9")
		mesh.material=mat
		var batch=MultiMesh.new()
		batch.transform_format=MultiMesh.TRANSFORM_3D
		batch.mesh=mesh
		batch.instance_count=group.size()
		for i in group.size():
			batch.set_instance_transform(i,group[i])
		var node=MultiMeshInstance3D.new()
		node.multimesh=batch
		chunk.add_child(node)

func _process(dt):
	if not grid or busy:
		return
	stats.text = "%d FPS   /   %d tiles   /   RAM %.0f MB   /   VRAM %.0f MB"%[Engine.get_frames_per_second(),chunks.size(),OS.get_static_memory_usage()/1048576.0,RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED)/1048576.0]
	if not get_viewport().gui_get_focus_owner() is LineEdit:
		var movement = Vector3(int(Input.is_key_pressed(KEY_D))-int(Input.is_key_pressed(KEY_A)),int(Input.is_key_pressed(KEY_E))-int(Input.is_key_pressed(KEY_Q)),int(Input.is_key_pressed(KEY_S))-int(Input.is_key_pressed(KEY_W)))
		if movement.length_squared()>0:
			pivot+=movement.rotated(Vector3.UP,0 if flat else yaw)*dt*max(distance,35)*(1.5 if Input.is_key_pressed(KEY_SHIFT) else .45)
			update_camera()
	var updates=0
	for z in 8:
		for x in 8:
			if refresh(Vector2i(x,z)):
				updates+=1
				if updates>=2:
					return

func _input(event):
	if event is InputEventMouseButton and not event.pressed and event.button_index==MOUSE_BUTTON_LEFT:
		dragging=false

func _unhandled_input(event):
	if busy or not grid:
		return
	if event is InputEventMouseButton and event.pressed:
		if event.button_index in [MOUSE_BUTTON_WHEEL_UP,MOUSE_BUTTON_WHEEL_DOWN]:
			distance=clampf(distance*(.86 if event.button_index==MOUSE_BUTTON_WHEEL_UP else 1.16),8,1650)
			update_camera()
		if event.button_index==MOUSE_BUTTON_LEFT:
			dragging=true
			if brush.selected:
				previous.append([grid.heights.duplicate(),grid.biomes.duplicate(),grid.roads.duplicate()])
				if previous.size()>8:
					previous.pop_front()
				stroke(event.position)
	if event is InputEventMouseMotion:
		if event.button_mask & MOUSE_BUTTON_MASK_RIGHT:
			yaw-=event.relative.x*.006
			pitch=clampf(pitch+event.relative.y*.005,.09,1.55)
		elif dragging:
			if brush.selected:
				stroke(event.position)
			else:
				pivot-=Vector3(event.relative.x,0,event.relative.y).rotated(Vector3.UP,0 if flat else yaw)*distance*.0013
		update_camera()

func stroke(pos):
	var start=cam.project_ray_origin(pos)
	var ray=cam.project_ray_normal(pos)
	if ray.y>=-.01:
		return
	var d=maxf(0,(95-start.y)/ray.y)
	var last=minf(4000,(-5-start.y)/ray.y)
	while d<=last:
		var p=start+d*ray
		var x=roundi(p.x/grid.stretch)+512
		var z=roundi(p.z)+512
		if x>=0 and x<1025 and z>=0 and z<1025 and p.y<=maxf(0,grid.at(x,z)):
			grid.paint(x,z,int(radius.value),brush.selected)
			for j in range(maxi(0,z-36)/128,mini(1023,z+36)/128+1):
				for i in range(maxi(0,x-36)/128,mini(1023,x+36)/128+1):
					lod.erase(Vector2i(i,j))
			break
		d+=.65

func undo():
	if previous.size():
		var state=previous.pop_back()
		grid.heights=state[0]
		grid.biomes=state[1]
		grid.roads=state[2]
		lod.clear()

func target():
	return output_dir.path_join("studio_"+str(int(Time.get_unix_time_from_system()*1000)))

func snapshot():
	if busy:
		return
	busy=true
	var path_out=target()
	var res=1024<<quality.selected
	var parts=maxi(1,res/4096)
	var tile_size=res/parts
	var err=DirAccess.make_dir_recursive_absolute(output_dir)
	var viewport=SubViewport.new()
	viewport.size=Vector2i(tile_size,tile_size)
	viewport.world_3d=get_world_3d()
	viewport.render_target_update_mode=SubViewport.UPDATE_DISABLED
	var lens=Camera3D.new()
	lens.environment=cam.environment
	viewport.add_child(lens)
	add_child(viewport)
	lens.global_transform=cam.global_transform
	var span=2*cam.near*tan(deg_to_rad(cam.fov)*.5)
	for y in parts:
		for x in parts:
			if err!=OK:
				break
			status.text=t("Rendering tile ","Рендер фрагмента ")+str(y*parts+x+1)+"/"+str(parts*parts)
			var offset=Vector2((x+.5)/parts-.5,.5-(y+.5)/parts)
			if flat:
				lens.set_orthogonal(cam.size/parts,cam.near,cam.far)
				lens.global_position=cam.global_position+cam.global_basis*Vector3(offset.x,offset.y,0)*cam.size
			else:
				lens.set_frustum(span/parts,offset*span,cam.near,cam.far)
			viewport.render_target_update_mode=SubViewport.UPDATE_ONCE
			await RenderingServer.frame_post_draw
			var suffix="" if parts==1 else "_%d_%d"%[x,y]
			err=viewport.get_texture().get_image().save_png(path_out+suffix+".png")
			progress.value=100.0*(y*parts+x+1)/(parts*parts)
	viewport.queue_free()
	if err==OK:
		notice(path_out)
	status.text=t("PNG saved","PNG сохранён") if err==OK else error_string(err)
	busy=false

func notice(out):
	var file=FileAccess.open(out+"-credits.txt",FileAccess.WRITE)
	if file:
		if path.begins_with("res:"):
			file.store_string(FileAccess.get_file_as_string("res://map-credits.txt"))
		elif path=="":
			file.store_string("Procedural island / seed "+str(running_seed))
		else:
			file.store_string("Local terrain. Consult the source package CREDITS.txt before sharing.")

func save_layer():
	if not grid:
		return
	busy=true
	progress.value=5
	status.text=t("Exporting layer…","Экспорт слоя…")
	await get_tree().process_frame
	await get_tree().process_frame
	var out=target()
	var mode=format.selected
	var res=1024<<quality.selected
	var err
	if mode==2:
		err=Output.write(grid,mode,res,out)
	else:
		var task=Thread.new()
		task.start(Output.write.bind(grid,mode,res,out))
		while task.is_alive():
			progress.indeterminate=true
			await get_tree().process_frame
		err=task.wait_to_finish()
	progress.indeterminate=false
	progress.value=100 if err==OK else 0
	status.text=t("Saved  /  ","Сохранено  /  ")+out.get_file() if err==OK else error_string(err)
	if err==OK:
		notice(out)
	busy=false

func smoke():
	if not grid:
		get_tree().quit(1)
		return
	print("TERRAIN ",grid.bounds," missing: ",grid.synthetic)
	var out=OS.get_environment("WBS_TEST_DIR")
	if out=="":
		out="user://checks"
	var h=grid.at(512,512)
	grid.paint(512,512,4,1)
	if grid.at(512,512)<=h:
		get_tree().quit(2)
		return
	for i in 5:
		if i==4 and grid.bounds.is_empty():
			continue
		var err=Output.write(grid,i,1024,out.path_join("test"))
		print("EXPORT ",i," ",error_string(err))
		if err!=OK:
			get_tree().quit(3)
			return
	var a=Grid.new()
	a.island(123)
	var b=Grid.new()
	b.island(123)
	if a.heights!=b.heights:
		get_tree().quit(4)
		return
	print("SMOKE OK")
	get_tree().quit()

func tour():
	var folder=OS.get_environment("WBS_TEST_DIR")
	if folder=="":
		return
	DirAccess.make_dir_recursive_absolute(folder)
	var quick = "--preview" in OS.get_cmdline_user_args()
	var frames=4 if quick else 120
	for scene in 6:
		main.visible=scene in [0,3,4]
		if scene==4:
			brush.select(0)
			source.select(1)
			await generate()
		if scene==3:
			brush.select(1)
			radius.value=18
		for f in frames:
			var t0=float(f)/(frames-1)
			var s=smoothstep(0,1,t0)
			match scene:
				0:
					pitch=1.36-.4*s
					distance=945-190*s
					yaw=-.22*s
				1:
					pivot=Vector3(0,1,0).lerp(grid.point(506,384),s)
					distance=755-619*s
					pitch=.96-.49*s
					yaw=-.22-.8*s
				2:
					pivot=grid.point(506,384)
					distance=136-80*s
					pitch=.47-.17*s
					yaw=-1.02+1.1*s
					clock.value=14.5+1.35*s
				3:
					clock.value=14
					pivot=grid.point(506,384)
					distance=118
					pitch=.61
					yaw=.08+.37*s
					if f%12==0 and t0<.8:
						grid.paint(510+roundi(s*26),392,18,1)
						for key in [Vector2i(3,3),Vector2i(4,3)]:
							lod.erase(key)
				4:
					distance=977-510*s
					pitch=1.26-.53*s
					yaw=.55*s
				5:
					pivot=Vector3(0,1,0).lerp(grid.point(380,520),s)
					distance=467-302*s
					pitch=.73-.39*s
					yaw=.55+.9*s
			update_camera()
			for j in (34 if quick or f==0 else 1):
				await get_tree().process_frame
			await RenderingServer.frame_post_draw
			get_viewport().get_texture().get_image().save_jpg(folder.path_join("shot%04d.jpg"%(scene*frames+f)),.97)
	get_tree().quit()

extends RefCounted

static func write(grid,mode,res,path):
	var dir = path.get_base_dir()
	if DirAccess.make_dir_recursive_absolute(dir)!=OK:
		return ERR_CANT_CREATE
	if mode==0 or mode==1:
		var img = grid.raster(mode==1,res)
		# Split 8K and 16K into tiles so a single buffer stays bounded.
		var parts = maxi(1,res/4096)
		for j in parts:
			for i in parts:
				var size = (img.get_width()-1)/parts
				var piece = img.get_region(Rect2i(i*size,j*size,size+1,size+1))
				piece.resize(res/parts,res/parts,Image.INTERPOLATE_BILINEAR)
				var target = path if parts==1 else path+"_%d_%d"%[i,j]
				if mode==0:
					if piece.save_png(target+".png")!=OK:
						return ERR_FILE_CANT_WRITE
				else:
					var floats = piece.get_data()
					var pixels = PackedByteArray()
					pixels.resize(floats.size()/2)
					for n in pixels.size()/2:
						pixels.encode_u16(n*2,roundi(floats.decode_float(n*4)*65535))
					var file = FileAccess.open(target+".r16",FileAccess.WRITE)
					if not file:
						return ERR_CANT_CREATE
					file.store_buffer(pixels)
					file.close()
	elif mode==2:
		var node = Node3D.new()
		var mat = StandardMaterial3D.new()
		mat.vertex_color_use_as_albedo=true
		for z in 8:
			for x in 8:
				var chunk = MeshInstance3D.new()
				chunk.mesh = grid.tile(x*128,z*128,2,false)
				chunk.mesh.surface_set_material(0,mat)
				node.add_child(chunk)
		var doc = GLTFDocument.new()
		var state = GLTFState.new()
		var result = doc.append_from_scene(node,state)
		if result==OK:
			result = doc.write_to_filesystem(state,path+".glb")
		node.free()
		return result
	elif mode==3:
		var f = FileAccess.open(path+".obj",FileAccess.WRITE)
		if not f:
			return ERR_CANT_CREATE
		for z in range(0,1025,2):
			for x in range(0,1025,2):
				var v = grid.point(x,z)
				f.store_line("v %.5f %.5f %.5f"%[v.x,v.y,v.z])
		for z in 512:
			for x in 512:
				var a = z*513+x+1
				f.store_line("f %d %d %d %d"%[a,a+513,a+514,a+1])
		f.close()
	else:
		if grid.bounds.is_empty():
			return ERR_UNAVAILABLE
		var features = []
		var box = grid.bounds
		for z in 1025:
			for x in 1025:
				var idx = z*1025+x
				if not grid.roads[idx] and grid.biomes[idx]!=7:
					continue
				var coord = [lerpf(box[0],box[2],(x+.5)/1025),lerpf(box[3],box[1],(z+.5)/1025)]
				features.append({"type":"Feature","geometry":{"type":"Point","coordinates":coord},
					"properties":{"class":"road" if grid.roads[idx] else "urban"}})
		var f = FileAccess.open(path+".geojson",FileAccess.WRITE)
		if not f:
			return ERR_CANT_CREATE
		f.store_string(JSON.stringify({"type":"FeatureCollection","features":features}))
		f.close()
	return OK

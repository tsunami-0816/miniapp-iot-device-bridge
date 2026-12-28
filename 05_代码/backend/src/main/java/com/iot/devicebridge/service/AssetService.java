package com.iot.devicebridge.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.UpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import com.iot.devicebridge.common.BizException;
import com.iot.devicebridge.common.ErrorCode;
import com.iot.devicebridge.common.PageData;
import com.iot.devicebridge.entity.Asset;
import com.iot.devicebridge.entity.AssetAnim;
import com.iot.devicebridge.entity.Device;
import com.iot.devicebridge.mapper.AssetAnimMapper;
import com.iot.devicebridge.mapper.AssetMapper;
import com.iot.devicebridge.mapper.DeviceMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import javax.imageio.ImageIO;
import java.awt.Image;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 素材域服务：上传校验（jpg/png、≤2MB、≤4000px）、缩略图、列表/详情/软删、下发（走指令通道，设备在线才下发）。
 * 文件落 {app.data-dir}/assets/，对外经 /files/assets/** 只读暴露。
 */
@Service
public class AssetService {
    private static final Logger log = LoggerFactory.getLogger(AssetService.class);
    private static final long MAX_BYTES = 2L * 1024 * 1024;
    private static final int MAX_SIDE = 4000;
    private static final int THUMB_WIDTH = 320;
    private static final Set<String> ALLOWED_EXT = Set.of("jpg", "jpeg", "png");
    private static final Set<String> ANIM_TYPES = Set.of("fade", "translate");
    private static final Set<String> RATIOS = Set.of("16:9", "4:3");

    private final AssetMapper assetMapper;
    private final AssetAnimMapper animMapper;
    private final DeviceMapper deviceMapper;
    private final DeviceService deviceService;
    private final CommandService commandService;
    private final ObjectMapper om = new ObjectMapper();
    private final Path assetsDir;

    public AssetService(AssetMapper assetMapper, AssetAnimMapper animMapper, DeviceMapper deviceMapper,
                        DeviceService deviceService, CommandService commandService,
                        @Value("${app.data-dir:./data}") String dataDir) {
        this.assetMapper = assetMapper;
        this.animMapper = animMapper;
        this.deviceMapper = deviceMapper;
        this.deviceService = deviceService;
        this.commandService = commandService;
        this.assetsDir = Paths.get(dataDir, "assets").toAbsolutePath().normalize();
        try {
            Files.createDirectories(assetsDir);
        } catch (IOException e) {
            log.warn("create assets dir failed: {}", e.getMessage());
        }
    }

    public Path getAssetsDir() {
        return assetsDir;
    }

    // ------------------------------------------------------------------ 上传

    public Map<String, Object> upload(String openid, MultipartFile file, String animType, Integer durationMs,
                                      String animParams, String ratio) {
        if (file == null || file.isEmpty()) {
            throw new BizException(ErrorCode.INVALID_PARAM, "文件不能为空");
        }
        if (file.getSize() > MAX_BYTES) {
            throw new BizException(ErrorCode.ASSET_UNSUPPORTED, "图片超过 2MB 上限");
        }
        String ext = extOf(file.getOriginalFilename());
        if (!ALLOWED_EXT.contains(ext)) {
            throw new BizException(ErrorCode.ASSET_UNSUPPORTED, "仅支持 jpg/jpeg/png");
        }
        String anim = animType == null || animType.isBlank() ? "fade" : animType.trim();
        if (!ANIM_TYPES.contains(anim)) {
            throw new BizException(ErrorCode.INVALID_PARAM, "animType 仅支持 fade/translate");
        }
        int dur = durationMs == null ? 500 : durationMs;
        if (dur < 200 || dur > 2000) {
            throw new BizException(ErrorCode.INVALID_PARAM, "durationMs 需在 200-2000");
        }
        String r = ratio == null || ratio.isBlank() ? "16:9" : ratio.trim();
        if (!RATIOS.contains(r)) {
            throw new BizException(ErrorCode.INVALID_PARAM, "ratio 仅支持 16:9/4:3");
        }
        byte[] bytes;
        try {
            bytes = file.getBytes();
        } catch (IOException e) {
            throw new BizException(ErrorCode.INTERNAL_ERROR, "读取上传文件失败");
        }
        BufferedImage img;
        try {
            img = ImageIO.read(new ByteArrayInputStream(bytes));
        } catch (IOException e) {
            img = null;
        }
        if (img == null) {
            throw new BizException(ErrorCode.ASSET_UNSUPPORTED, "文件不是有效图片（仅 jpg/png）");
        }
        int w = img.getWidth();
        int h = img.getHeight();
        if (w <= 0 || h <= 0 || w > MAX_SIDE || h > MAX_SIDE) {
            throw new BizException(ErrorCode.ASSET_UNSUPPORTED, "图片尺寸超限（单边 ≤4000px）");
        }
        String base = java.util.UUID.randomUUID().toString().replace("-", "");
        String storeExt = "png".equals(ext) ? "png" : "jpg";
        String fileName = base + "." + storeExt;
        String thumbName = base + "_thumb.jpg";
        try {
            Files.write(assetsDir.resolve(fileName), bytes);
            BufferedImage thumb = scaleToWidth(img, THUMB_WIDTH);
            ImageIO.write(thumb, "jpg", assetsDir.resolve(thumbName).toFile());
        } catch (IOException e) {
            throw new BizException(ErrorCode.INTERNAL_ERROR, "保存图片失败");
        }
        Asset a = new Asset();
        a.ownerOpenid = openid;
        a.path = "assets/" + fileName;
        a.thumbPath = "assets/" + thumbName;
        a.width = w;
        a.height = h;
        a.sizeBytes = bytes.length;
        a.ratio = r;
        a.status = "active";
        a.createdAt = LocalDateTime.now();
        a.updatedAt = LocalDateTime.now();
        assetMapper.insert(a);

        AssetAnim animRow = new AssetAnim();
        animRow.assetId = a.id;
        animRow.animType = anim;
        animRow.durationMs = dur;
        animRow.params = animParams == null || animParams.isBlank() ? null : animParams;
        animRow.createdAt = LocalDateTime.now();
        animRow.updatedAt = LocalDateTime.now();
        animMapper.insert(animRow);
        return view(a, animRow);
    }

    // ------------------------------------------------------------------ 查询 / 删除

    public Map<String, Object> list(String openid, int page, int size) {
        PageData.checkPage(page, size);
        Page<Asset> p = assetMapper.selectPage(new Page<>(page, size),
                new QueryWrapper<Asset>().eq("owner_openid", openid).eq("status", "active").orderByDesc("id"));
        List<Map<String, Object>> items = new ArrayList<>();
        for (Asset a : p.getRecords()) {
            items.add(view(a, animOf(a.id)));
        }
        return new LinkedHashMap<>(Map.of("items", (Object) items, "total", p.getTotal(), "page", page, "size", size));
    }

    public Map<String, Object> detail(Long id, String openid) {
        Asset a = requireOwned(id, openid);
        return view(a, animOf(a.id));
    }

    public void delete(Long id, String openid) {
        Asset a = requireOwned(id, openid);
        assetMapper.update(null, new UpdateWrapper<Asset>().eq("id", a.id).set("status", "deleted").set("updated_at", LocalDateTime.now()));
    }

    // ------------------------------------------------------------------ 下发

    public Map<String, Object> deploy(Long id, String openid, Map<String, Object> body) {
        Asset a = requireOwned(id, openid);
        if (body == null || body.get("sn") == null || String.valueOf(body.get("sn")).isBlank()) {
            throw new BizException(ErrorCode.INVALID_PARAM, "sn 不能为空");
        }
        String sn = String.valueOf(body.get("sn")).trim();
        Device d = deviceService.requireOwned(sn, openid);
        AssetAnim anim = animOf(a.id);
        if (body.get("durationMs") != null) {
            Integer dur = toInt(body.get("durationMs"));
            if (dur == null || dur < 200 || dur > 2000) {
                throw new BizException(ErrorCode.INVALID_PARAM, "durationMs 需在 200-2000");
            }
            if (anim == null) {
                anim = new AssetAnim();
                anim.animType = "fade";
            }
            anim.durationMs = dur;
        }
        Map<String, Object> animPayload = new LinkedHashMap<>();
        animPayload.put("type", anim == null ? "fade" : anim.animType);
        animPayload.put("durationMs", anim == null ? 500 : anim.durationMs);
        if (anim != null && anim.params != null) {
            animPayload.put("params", parseJson(anim.params));
        }
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("assetId", a.id);
        payload.put("imageUrl", "/files/assets/" + fileNameOf(a.path));
        payload.put("ratio", a.ratio);
        payload.put("anim", animPayload);
        String messageId = body.get("messageId") == null ? null : String.valueOf(body.get("messageId")).trim();
        if (messageId != null && messageId.isEmpty()) {
            messageId = null;
        }
        // I-02 返工（D-33）：下发成功≠设备已应用；current_asset_id 改由 CommandService.onCmdAck 在设备 ACK(ok=true) 后更新，
        // 失败/超时场景保持旧素材不变（不再在 dispatch 时立即改）。
        return commandService.dispatch(d, "asset", payload, messageId);
    }

    // ------------------------------------------------------------------ 内部工具

    private Asset requireOwned(Long id, String openid) {
        Asset a = assetMapper.selectById(id);
        if (a == null || !"active".equals(a.status)) {
            throw new BizException(ErrorCode.NOT_FOUND, "素材不存在");
        }
        if (openid == null || !openid.equals(a.ownerOpenid)) {
            throw new BizException(ErrorCode.FORBIDDEN, "无权访问该素材");
        }
        return a;
    }

    private AssetAnim animOf(Long assetId) {
        return animMapper.selectOne(new QueryWrapper<AssetAnim>().eq("asset_id", assetId).orderByDesc("id").last("limit 1"));
    }

    private Map<String, Object> view(Asset a, AssetAnim anim) {
        Map<String, Object> v = new LinkedHashMap<>();
        v.put("id", a.id);
        v.put("imageUrl", "/files/assets/" + fileNameOf(a.path));
        v.put("thumbUrl", "/files/assets/" + fileNameOf(a.thumbPath));
        v.put("width", a.width);
        v.put("height", a.height);
        v.put("sizeBytes", a.sizeBytes);
        v.put("ratio", a.ratio);
        v.put("status", a.status);
        if (anim != null) {
            Map<String, Object> am = new LinkedHashMap<>();
            am.put("type", anim.animType);
            am.put("durationMs", anim.durationMs);
            am.put("params", anim.params == null ? null : parseJson(anim.params));
            v.put("anim", am);
        } else {
            v.put("anim", null);
        }
        v.put("createdAt", a.createdAt);
        return v;
    }

    private static String fileNameOf(String path) {
        if (path == null) {
            return "";
        }
        int i = path.lastIndexOf('/');
        return i >= 0 ? path.substring(i + 1) : path;
    }

    private static BufferedImage scaleToWidth(BufferedImage src, int targetW) {
        int w = src.getWidth();
        int h = src.getHeight();
        int tw = Math.min(targetW, w);
        int th = Math.max(1, (int) Math.round(h * (tw / (double) w)));
        BufferedImage out = new BufferedImage(tw, th, BufferedImage.TYPE_INT_RGB);
        Image scaled = src.getScaledInstance(tw, th, Image.SCALE_SMOOTH);
        out.getGraphics().drawImage(scaled, 0, 0, null);
        return out;
    }

    private static String extOf(String name) {
        if (name == null) {
            return "";
        }
        int i = name.lastIndexOf('.');
        return i < 0 ? "" : name.substring(i + 1).toLowerCase();
    }

    private Object parseJson(String json) {
        try {
            return om.readValue(json, new TypeReference<Object>() {
            });
        } catch (Exception e) {
            return json;
        }
    }

    private static Integer toInt(Object o) {
        if (o instanceof Number n) {
            return n.intValue();
        }
        try {
            return Integer.parseInt(String.valueOf(o).trim());
        } catch (Exception e) {
            return null;
        }
    }
}